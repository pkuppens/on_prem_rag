# authentication Specification

## Purpose

Registration, sign-in and session tokens of the auth service. Implements SR-007 and SSR-AUTH-001
([system requirements](../../../docs/requirements/SYSTEM_REQUIREMENTS.md#sr-007--authentication-and-sessions)).

This describes the auth service, and the session check of the query service, which is off unless configured
([ADR 0001](../../../docs/adr/0001-security-controls-on-the-query-path.md)).

## Requirements

### Requirement: Registration

The auth service SHALL create a user from a unique username and a password, SHALL store only a salted hash of the
password, and SHALL NOT return the password or its hash.

#### Scenario: New user

- **WHEN** a client posts an unused username and a password to `/register`
- **THEN** the response is 200 with the user's id, username, e-mail and roles, without password fields

#### Scenario: Password stored as a hash

- **WHEN** a user is registered
- **THEN** the stored value is a bcrypt hash that differs from the password, and differs between two hashes of it

#### Scenario: Username already taken

- **WHEN** a client registers a username that exists
- **THEN** the response is 400

#### Scenario: Missing fields

- **WHEN** a client registers without a username or without a password
- **THEN** the response is 422

### Requirement: Sign-in with a password

`POST /login` SHALL return a session token for a correct username and password, and 401 otherwise.

#### Scenario: Correct password

- **WHEN** a registered user signs in with their password
- **THEN** the response holds a token with which `GET /me` returns that user

#### Scenario: Wrong password or unknown user

- **WHEN** the password is wrong, or the username does not exist
- **THEN** the response is 401 with the same message in both cases

#### Scenario: Account without a password

- **GIVEN** a user created through an external identity provider
- **WHEN** a client signs in to that username with a password
- **THEN** the response is 401

### Requirement: Session tokens

`GET /me` SHALL require a valid session token. A session SHALL end after 30 minutes without use, or on logout.

#### Scenario: No token or unknown token

- **WHEN** `GET /me` is requested without a token, or with an unknown one
- **THEN** the response is 401

#### Scenario: Idle session expires

- **GIVEN** a session that was last used more than 30 minutes ago
- **WHEN** its token is used
- **THEN** the response is 401 and the session is removed

#### Scenario: Use keeps a session alive

- **GIVEN** a session that was last used less than 30 minutes ago
- **WHEN** its token is used
- **THEN** the response is 200 and the idle period starts again

#### Scenario: Logout

- **WHEN** a client posts its token to `/logout`
- **THEN** that token no longer works, and the sessions of other users still do

### Requirement: External identity providers

Sign-in through Google or Microsoft SHALL be offered only when the provider is configured.

#### Scenario: Provider not configured

- **WHEN** the sign-in or callback route of an unconfigured provider is requested
- **THEN** the response is 501

#### Scenario: Configured providers are listed

- **WHEN** a client requests `/oauth/providers`
- **THEN** the response lists exactly the configured providers with their sign-in URLs

#### Scenario: Redirect to the provider

- **WHEN** the sign-in route of a configured provider is requested
- **THEN** the client is redirected to the provider, with this service's callback route as return address

#### Scenario: First external sign-in

- **WHEN** a provider callback reports an e-mail address that no user has
- **THEN** a user without a password is created and the response holds a working session token

#### Scenario: Returning external user

- **WHEN** a provider callback reports the e-mail address of a user created through a provider
- **THEN** the response holds a session token for that user and no second user is created

#### Scenario: E-mail address of a password account

- **GIVEN** a user who registered with a password and an e-mail address
- **WHEN** a provider callback reports that e-mail address
- **THEN** the response is 409 and no session is created

#### Scenario: Display name already taken

- **WHEN** a first external sign-in carries a display name that is another user's username
- **THEN** a separate user is created with the e-mail address as username

#### Scenario: Provider sign-in fails

- **WHEN** the provider rejects the callback, or reports no e-mail address
- **THEN** the response is 401, without error details unless server debugging is on, and no user is created

### Requirement: The query service can require a session

With `AUTH_REQUIRED=true` the query service SHALL answer `/api/v1` routes, except health checks, only for a valid
session of the auth service.

#### Scenario: Signed-in request

- **WHEN** a request carries a valid session token
- **THEN** it is handled

#### Scenario: Request without a valid session

- **WHEN** the token is missing, unknown or ended by logout
- **THEN** the response is 401

#### Scenario: Open routes

- **WHEN** a health check is requested without a token
- **THEN** it is answered

#### Scenario: Auth service unavailable

- **WHEN** the auth service cannot be reached or fails
- **THEN** the response is 503 and the request is not handled

#### Scenario: Sign-in not required

- **WHEN** `AUTH_REQUIRED` is not set to true
- **THEN** requests are handled without a token

