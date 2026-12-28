# conversation-history Specification

## Purpose

Conversations of a signed-in user, stored by the query service so that one can be resumed. It is not memory across
conversations ([ADR 0002](../../../docs/adr/0002-remove-the-medical-conversation-pipeline-and-chainlit.md)).

## Requirements

### Requirement: Conversations need a signed-in user

Conversations SHALL be stored per signed-in user. Without sign-in (`AUTH_REQUIRED` not true) there is no owner, and the
query service SHALL refuse to store or read conversations.

#### Scenario: Sign-in is not required

- **WHEN** a client creates, lists, reads, deletes or continues a conversation while sign-in is off
- **THEN** the response is 403 and nothing is stored

### Requirement: Stored conversations

A user SHALL be able to create, list, read and delete their own conversations at `/api/v1/conversations`, and to continue
one by sending its `conversation_id` to `/api/v1/chat` or `/api/v1/chat/stream`. Message texts are stored unencrypted in
`CONVERSATIONS_DB_PATH`.

#### Scenario: Resume a conversation

- **WHEN** a user posts to an existing conversation id
- **THEN** earlier messages come from the store, not from the client
- **AND** the question and the answer are added to the conversation

#### Scenario: Failed answer

- **WHEN** answering in a conversation fails
- **THEN** the conversation is unchanged

#### Scenario: Other users' conversations

- **WHEN** a user asks for a conversation id owned by another user
- **THEN** the response is 404, the same as for an unknown id
- **AND** the attempt is recorded in the audit trail

#### Scenario: Delete a conversation

- **WHEN** a user deletes their conversation
- **THEN** its messages are gone and a later read returns 404

#### Scenario: Retention

- **WHEN** a conversation has not changed for longer than `CONVERSATION_RETENTION_DAYS` (default 30)
- **THEN** it is removed at the next use of the store, and reading it returns 404
