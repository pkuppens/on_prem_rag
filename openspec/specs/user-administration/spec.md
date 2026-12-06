# user-administration Specification

## Purpose

Creating users and giving them roles, which only an administrator may do. Part of SR-011 as decided in
[ADR 0001](../../../docs/adr/0001-security-controls-on-the-query-path.md); the roles are used by
[access-control](../access-control/spec.md). The routes are in the auth service, next to the users.

## Requirements

### Requirement: Only administrators

The routes under `/admin/users` SHALL be usable only by a signed-in user whose roles include `admin`.

#### Scenario: Only administrators

- **WHEN** a user without the role `admin` (or without a token) uses an admin route
- **THEN** the response is 403 (401 without a valid token)

#### Scenario: Administrator who is also a care provider

- **WHEN** a user holds the roles `gp,admin`
- **THEN** that user may use the admin routes and the care-provider routes

### Requirement: Manage users and roles

An administrator SHALL be able to list, create and delete users and to change their roles.

#### Scenario: Create a user

- **WHEN** an administrator posts a new username, a password and roles
- **THEN** the user exists with those roles and can sign in; a taken username gives 400

#### Scenario: Change roles

- **WHEN** an administrator sets the roles of a user
- **THEN** the new roles apply to the user's next request, also with a session that already exists

#### Scenario: Invalid roles

- **WHEN** the roles are empty, unknown, or combine `auditor` with another role
- **THEN** the response is 422 and nothing changes

#### Scenario: Delete a user

- **WHEN** an administrator deletes a user
- **THEN** the user and their sessions are gone

#### Scenario: The last administrator stays

- **WHEN** a change would leave no user with the role `admin`
- **THEN** the response is 409 and nothing changes

### Requirement: First administrator

The first administrator SHALL be created outside the web application, with `uv run create-admin <username>`.

#### Scenario: First administrator

- **WHEN** the command runs for a new username with a password, or for an existing username
- **THEN** that user has the role `admin` (an existing user keeps their password)
