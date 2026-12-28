# speech-to-text Specification

## Purpose

Transcription of recorded speech, optionally corrected for medical language, and questions asked by voice. Implements
UR-004 within SR-004 ([requirements traceability](../../../docs/requirements/REQUIREMENTS_TRACEABILITY_MATRIX.md)).

## Requirements

### Requirement: Transcription with correction

`POST /api/v1/speech/transcribe` SHALL transcribe the uploaded audio and, unless correction is switched off, SHALL correct
the transcript for the given user role and conversation. It SHALL return both the draft and the corrected text.

#### Scenario: Corrected transcript

- **WHEN** a client uploads supported audio with a role, language and conversation context
- **THEN** the response holds the draft text, the corrected text, `was_corrected`, the models used and the processing time
- **AND** the corrector received the role and the conversation context

#### Scenario: Correction switched off

- **WHEN** `enable_correction` is false
- **THEN** the corrected text equals the draft, no correction is reported and the corrector is not called

#### Scenario: Unreadable context is ignored

- **WHEN** the conversation context or session metadata is not valid JSON of the expected shape
- **THEN** the audio is transcribed without it

#### Scenario: Changed measurement

- **WHEN** the correction differs from the draft in a number, unit or period, other than in how a unit is spelled
- **THEN** the corrected text equals the draft, no edits are reported and the correction says why it was rejected

### Requirement: Draft transcription

`POST /api/v1/speech/transcribe/draft` SHALL return the uncorrected text, language, confidence and duration.

#### Scenario: Draft

- **WHEN** a client uploads supported audio to the draft route
- **THEN** the response holds text, language, confidence and duration

### Requirement: Audio is validated

The speech routes and `POST /api/v1/qa/voice` SHALL reject audio they cannot process, before transcribing it.

#### Scenario: Rejected audio

- **WHEN** the file is empty, has an unsupported extension or is larger than 50 MB
- **THEN** the response is 400 and nothing is transcribed

#### Scenario: Unknown role

- **WHEN** the role is not `gp`, `patient` or `admin`
- **THEN** the response is 400 and nothing is transcribed

### Requirement: Engine failures are reported

A failure of the speech engine SHALL be reported as an error, and the information route SHALL stay reachable.

#### Scenario: Transcription fails

- **WHEN** the transcription engine raises an error
- **THEN** the response is 500 and the detail reports an internal error without the exception text

#### Scenario: Service information

- **WHEN** a client requests `/api/v1/speech/info`
- **THEN** the response describes the models, the supported formats and the limits
- **AND** when the engine cannot be described, the response is 200 with an `error` field

### Requirement: Question by voice

`POST /api/v1/qa/voice` SHALL transcribe the audio and answer the transcribed question with sources.

#### Scenario: Spoken question

- **WHEN** a client uploads audio holding a question
- **THEN** the response holds the answer with its sources, the transcription, its language and latency

#### Scenario: No speech

- **WHEN** the transcription is empty
- **THEN** the response is 400 and no question is asked
