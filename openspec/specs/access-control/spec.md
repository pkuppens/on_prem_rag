# access-control Specification

## Purpose

Authorisation of signed-in users in the query service. Implements the access-control part of SR-011 as decided in
[ADR 0001](../../../docs/adr/0001-security-controls-on-the-query-path.md). It applies when sign-in is required
([authentication](../authentication/spec.md)).

## Requirements

### Requirement: Records require a care-provider role

With `AUTH_REQUIRED=true`, reading, searching, asking about, adding and deleting documents SHALL require the role
`gp`; other roles SHALL receive 403.

#### Scenario: Care provider

- **WHEN** a user with the role `gp` uses these routes
- **THEN** the request is permitted

#### Scenario: Role without access to records

- **WHEN** a user whose only roles are `admin`, `auditor`, `patient`, `user` or unknown uses these routes
- **THEN** the response is 403

#### Scenario: Several roles

- **WHEN** a user holds several roles, for example `gp,admin`
- **THEN** the user may do whatever any one of the roles permits

#### Scenario: Default role

- **WHEN** `AUTH_DEFAULT_ROLE` names a role
- **THEN** accounts with the unassigned role `user` are treated as that role

#### Scenario: Routes without records

- **WHEN** a signed-in user asks for parameter sets, speech information or health
- **THEN** no role is required

#### Scenario: Sign-in not required

- **WHEN** `AUTH_REQUIRED` is not set to true
- **THEN** no role is checked
