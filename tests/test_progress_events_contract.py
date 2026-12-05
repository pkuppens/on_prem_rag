"""Contract tests for the upload progress WebSocket.

Scenarios of openspec/specs/progress-events/spec.md (SR-001, SR-004). The app, the WebSocket route and the progress
notifier are real; the tests play the part of document processing by sending events to the notifier.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from backend.ingestion.infrastructure.progress import ProgressEvent, ProgressNotifier
from backend.query_service.api import websocket as websocket_api
from backend.query_service.api.app import app

URL = "/ws/upload-progress"


@pytest.fixture
def progress():
    """A client sharing one event loop, with a fresh notifier; call ``send`` to report processing progress."""
    notifier = ProgressNotifier()
    with patch.object(websocket_api, "progress_notifier", notifier), TestClient(app) as client:

        class Progress:
            connect = staticmethod(lambda: client.websocket_connect(URL))

            @staticmethod
            def send(file_id: str, percent: int, message: str = "") -> None:
                client.portal.call(notifier.notify, ProgressEvent(file_id, percent, message))

        yield Progress


def ready(socket) -> None:
    """Wait until the server handles messages, which is after it has subscribed the client."""
    socket.send_text("ping")
    while socket.receive_text() != "pong":
        pass


def update(socket) -> dict:
    message = socket.receive_json()
    assert set(message) == {"type", "file_id", "progress", "message", "timestamp", "isComplete", "error"}
    assert message["type"] == "progress_update"
    return message


@pytest.mark.requirement("progress-events", "Processing step")
def test_every_client_receives_a_step(progress):
    with progress.connect() as first, progress.connect() as second:
        ready(first)
        ready(second)

        progress.send("leaflet.pdf", 40, "Chunking")

        for socket in (first, second):
            message = update(socket)
            assert (message["file_id"], message["progress"], message["message"]) == ("leaflet.pdf", 40, "Chunking")
            assert (message["isComplete"], message["error"]) == (False, None)


@pytest.mark.requirement("progress-events", "Completion")
def test_completion(progress):
    with progress.connect() as socket:
        ready(socket)

        progress.send("leaflet.pdf", 100, "Done")

        message = update(socket)
        assert (message["isComplete"], message["error"]) == (True, None)


@pytest.mark.requirement("progress-events", "Failure")
def test_failure(progress):
    with progress.connect() as socket:
        ready(socket)

        progress.send("leaflet.pdf", -1, "Corrupt file")

        message = update(socket)
        assert (message["progress"], message["isComplete"], message["error"]) == (-1, False, "Corrupt file")


@pytest.mark.requirement("progress-events", "Disconnected client")
def test_remaining_client_is_still_served(progress):
    with progress.connect() as staying:
        ready(staying)
        with progress.connect() as leaving:
            ready(leaving)

        progress.send("leaflet.pdf", 40)

        assert update(staying)["progress"] == 40


@pytest.mark.requirement("progress-events", "Connect during processing")
def test_initial_state_lists_only_active_files(progress):
    progress.send("busy.pdf", 40)
    progress.send("done.pdf", 100)
    progress.send("failed.pdf", -1, "Corrupt file")

    with progress.connect() as socket:
        assert socket.receive_json() == {"type": "initial_state", "data": {"busy.pdf": 40}}


@pytest.mark.requirement("progress-events", "Ping")
def test_ping(progress):
    with progress.connect() as socket:
        socket.send_text("ping")
        assert socket.receive_text() == "pong"

        socket.send_json({"type": "ping", "timestamp": 123})
        assert socket.receive_json() == {"type": "pong", "timestamp": 123}


@pytest.mark.requirement("progress-events", "Unknown message")
@pytest.mark.parametrize("message", ["hello", '{"type": "pong"}', '{"type": "other"}'])
def test_unknown_message_keeps_the_connection(progress, message):
    with progress.connect() as socket:
        socket.send_text(message)

        ready(socket)
