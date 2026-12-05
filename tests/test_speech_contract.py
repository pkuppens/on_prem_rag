"""Contract tests for the speech routes and the voice question route.

Scenarios of openspec/specs/speech-to-text/spec.md (UR-004, SR-004). The app, validation, the speech service and the query
orchestrator are real; the transcription engine, the correcting model, retrieval and generation are faked.
"""

from __future__ import annotations

import itertools
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.query_service.api import ask, stt
from backend.query_service.api.app import app
from backend.query_service.application.query_orchestrator import QueryOrchestrator
from backend.stt.models import CorrectionResult, TranscriptionResult, UserRole
from backend.stt.service import STTService

TRANSCRIBE = "/api/v1/speech/transcribe"
DRAFT = "/api/v1/speech/transcribe/draft"
VOICE = "/api/v1/qa/voice"
AUDIO_ROUTES = [TRANSCRIBE, DRAFT, VOICE]
_hosts = itertools.count()


@pytest.fixture
def speech():
    """The speech and voice routes with a fake engine; ``heard`` sets what the engine transcribes."""
    transcriber = MagicMock()
    transcriber.model_size = "fake-whisper"
    transcriber.get_model_info.return_value = {"model_size": "fake-whisper"}
    corrector = MagicMock()
    corrector.model = "fake-llm"
    corrector.get_model_info.return_value = {"model": "fake-llm"}
    corrector.correct.return_value = CorrectionResult(
        original_text="de patiente", corrected_text="de patiënt", correction_confidence=0.9
    )
    retrieval = MagicMock()
    retrieval.retrieve.return_value = [
        {"document_name": "leaflet.pdf", "page_number": 2, "similarity_score": 0.9, "text": "One tablet daily."}
    ]
    completion = MagicMock()
    completion.generate.return_value = "One tablet daily."

    def heard(text: str, error: Exception | None = None) -> None:
        result = TranscriptionResult(text=text, language="nl", confidence=0.8, duration_seconds=1.5)
        transcriber.transcribe_bytes.return_value = result
        transcriber.transcribe_bytes.side_effect = error

    heard("de patiente")
    service = STTService(transcriber=transcriber, corrector=corrector)
    orchestrator = QueryOrchestrator(retrieval_service=retrieval, completion_service=completion)
    with (
        patch.object(stt, "get_stt_service", return_value=service),
        patch.object(ask, "get_stt_service", return_value=service),
        patch.object(ask, "orchestrator", orchestrator),
    ):
        client = TestClient(app, client=(f"speech-contract-{next(_hosts)}", 50000))
        yield SimpleNamespace(client=client, transcriber=transcriber, corrector=corrector, retrieval=retrieval, heard=heard)


def send(speech, path: str, name: str = "question.wav", audio: bytes = b"RIFFaudio", **form):
    return speech.client.post(path, files={"audio": (name, audio, "audio/wav")}, data=form)


class TestTranscriptionWithCorrection:
    @pytest.mark.requirement("speech-to-text", "Corrected transcript")
    def test_draft_and_corrected_text(self, speech):
        context = '[{"role": "user", "content": "over de dosering"}]'

        response = send(speech, TRANSCRIBE, role="PATIENT", language="nl", conversation_context=context)

        assert response.status_code == 200
        body = response.json()
        assert (body["draft_text"], body["corrected_text"], body["was_corrected"]) == ("de patiente", "de patiënt", True)
        assert (body["model_used"], body["correction_model_used"]) == ("fake-whisper", "fake-llm")
        assert body["transcription"]["language"] == "nl"
        assert body["processing_time_ms"] >= 0
        call = speech.corrector.correct.call_args.kwargs
        assert call["role"] == UserRole.PATIENT
        assert call["conversation_context"] == [{"role": "user", "content": "over de dosering"}]

    @pytest.mark.requirement("speech-to-text", "Correction switched off")
    def test_correction_off(self, speech):
        body = send(speech, TRANSCRIBE, enable_correction="false").json()

        assert body["corrected_text"] == body["draft_text"] == "de patiente"
        assert (body["correction"], body["was_corrected"], body["correction_model_used"]) == (None, False, None)
        speech.corrector.correct.assert_not_called()

    @pytest.mark.requirement("speech-to-text", "Unreadable context is ignored")
    @pytest.mark.parametrize("value", ["not json", '"a string"'])
    def test_unreadable_context(self, speech, value):
        response = send(speech, TRANSCRIBE, conversation_context=value, session_metadata=value)

        assert response.status_code == 200
        call = speech.corrector.correct.call_args.kwargs
        assert (call["conversation_context"], call["session_metadata"]) == ([], {})


class TestDraftTranscription:
    @pytest.mark.requirement("speech-to-text", "Draft")
    def test_draft(self, speech):
        response = send(speech, DRAFT)

        assert response.json() == {"text": "de patiente", "language": "nl", "confidence": 0.8, "duration_seconds": 1.5}
        speech.corrector.correct.assert_not_called()


class TestAudioValidation:
    @pytest.mark.requirement("speech-to-text", "Rejected audio")
    @pytest.mark.parametrize("path", AUDIO_ROUTES)
    @pytest.mark.parametrize("upload", [{"audio": b""}, {"name": "notes.txt"}], ids=["empty", "extension"])
    def test_unusable_audio(self, speech, path, upload):
        response = send(speech, path, **upload)

        assert response.status_code == 400
        speech.transcriber.transcribe_bytes.assert_not_called()

    @pytest.mark.requirement("speech-to-text", "Rejected audio")
    @pytest.mark.parametrize(
        ("path", "module", "limit"),
        [(TRANSCRIBE, stt, "MAX_AUDIO_SIZE"), (DRAFT, stt, "MAX_AUDIO_SIZE"), (VOICE, ask, "MAX_VOICE_AUDIO_SIZE")],
    )
    def test_oversized_audio(self, speech, monkeypatch, path, module, limit):
        monkeypatch.setattr(module, limit, 4)

        assert send(speech, path, audio=b"12345").status_code == 400
        speech.transcriber.transcribe_bytes.assert_not_called()

    @pytest.mark.requirement("speech-to-text", "Unknown role")
    def test_unknown_role(self, speech):
        assert send(speech, TRANSCRIBE, role="nurse").status_code == 400
        speech.transcriber.transcribe_bytes.assert_not_called()


class TestEngineFailures:
    @pytest.mark.requirement("speech-to-text", "Transcription fails")
    @pytest.mark.parametrize("path", AUDIO_ROUTES)
    def test_engine_error(self, speech, path):
        speech.heard("", error=RuntimeError("model file missing"))

        response = send(speech, path)

        assert response.status_code == 500
        assert "internal error" in response.json()["detail"] and "model file missing" not in response.text

    @pytest.mark.requirement("speech-to-text", "Service information")
    def test_info(self, speech):
        body = speech.client.get("/api/v1/speech/info").json()

        assert body["service"] == {"transcriber": {"model_size": "fake-whisper"}, "corrector": {"model": "fake-llm"}}
        assert ".wav" in body["supported_formats"]
        assert (body["max_file_size_mb"], body["max_duration_seconds"]) == (50, 600)

    @pytest.mark.requirement("speech-to-text", "Service information")
    def test_info_when_the_engine_is_unavailable(self, speech):
        speech.transcriber.get_model_info.side_effect = RuntimeError("no engine")

        response = speech.client.get("/api/v1/speech/info")

        assert response.status_code == 200
        assert response.json() == {"error": "no engine"}


class TestQuestionByVoice:
    @pytest.mark.requirement("speech-to-text", "Spoken question")
    def test_answer_with_sources(self, speech):
        speech.heard("  What is the dose?  ")

        response = send(speech, VOICE)

        assert response.status_code == 200
        body = response.json()
        assert body["answer"] == "One tablet daily."
        assert body["sources"][0]["document_name"] == "leaflet.pdf"
        assert (body["transcription_text"], body["transcription_language"]) == ("What is the dose?", "nl")
        assert body["transcription_latency_ms"] >= 0
        assert speech.retrieval.retrieve.call_args.kwargs["query"] == "What is the dose?"

    @pytest.mark.requirement("speech-to-text", "No speech")
    def test_silence(self, speech):
        speech.heard("   ")

        assert send(speech, VOICE).status_code == 400
        speech.retrieval.retrieve.assert_not_called()
