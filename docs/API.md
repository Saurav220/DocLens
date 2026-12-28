# REST API design

Proposed contracts under `/api/v1`. Publish the implementation as OpenAPI. Use a browser session with CSRF protection for mutations or a scoped bearer token. Enforce ownership for both. Paths below are relative to the API prefix.

## Routes

Phase 2 implements the account, recovery and token routes plus the document list. Uploads, document details and subsequent resource families remain planned. The running API publishes its exact schema at `/openapi.json`.

| Method and path | Input and outcome |
| --- | --- |
| POST /auth/register, /auth/login | Email and password. Create account or establish session |
| POST /auth/logout, /auth/logout-all | Revoke current or all browser sessions |
| GET /auth/csrf | Recover the current session’s CSRF token after a page reload |
| POST /auth/forgot-password, /auth/reset-password | Request recovery by email or submit a recovery token and new password. A successful reset revokes all browser sessions and personal API tokens for that account |
| GET, PATCH, DELETE /users/me | Read profile, change preferences or confirm permanent removal |
| GET, POST /api-tokens | List metadata or issue scoped token with expiry. Return secret once |
| DELETE /api-tokens/{id} | Revoke token |
| GET, POST /documents | Paginate library or upload multipart files. Return one result per file |
| GET, DELETE /documents/{id} | Read metadata or revoke access and queue cleanup |
| GET, POST /documents/{id}/versions | List revisions or submit replacement |
| GET /documents/{id}/versions/{version}/content | Read authorized original or structured preview |
| GET /ingestion-jobs/{id} | Read stage, progress and sanitized error |
| POST /ingestion-jobs/{id}/retry, /ingestion-jobs/{id}/cancel | Retry failed work or request cancellation |
| POST /search | Query and scope. Return ranked passages with source locations |
| GET, POST /conversations | List saved chats or create a conversation with mode and scope |
| GET, PATCH, DELETE /conversations/{id} | Read, update selection or remove conversation |
| GET /conversations/{id}/messages | Paginate history |
| POST /messages | Submit question and conversation handle. Return accepted operation |
| GET /messages/{id} | Read answer, state and citations |
| POST /messages/{id}/regenerate, /messages/{id}/cancel | Start another attempt or cancel current generation |
| GET /messages/{id}/citations/{number} | Resolve cited version and passage, or indicate unavailable |
| GET /messages/{id}/diagnostics | Return owner-only retrieval details while retained |
| POST /feedback | Submit message ID and vote |
| GET, POST /evaluations/datasets | List or register labeled datasets |
| GET, POST /evaluations/runs | List or start runs by dataset and configuration |
| GET /evaluations/runs/{id} | Read aggregate metrics and case outcomes |

## Account walkthrough

Run this example from the root with the local API up. It creates a disposable account, checks the session, issues a read-only token and deletes the account. The password and token stay in memory.

```sh
uv run python scripts/demo_accounts.py
```

1. POST JSON with `email` and `password` to `/auth/register` and then `/auth/login`. Passwords must contain 12–256 characters. Keep the HttpOnly session cookie and the login response’s `csrf_token`.
2. GET `/users/me`. For browser mutations, submit the cookie and the `X-CSRF-Token` header. PATCH `/users/me` with a theme (system, light or dark) or inference preference (local or cloud). Saving a preference does not authorize transmission.
3. POST `/api-tokens` with `{"label":"reader","scopes":["documents:read"],"days":30}`. Save the returned token once. Expiry defaults to 30 days and accepts 1–365 days. GET `/documents` accepts the session or `Authorization: Bearer <token>`. A bearer credential takes precedence over a cookie. Browser account management rejects bearer credentials.
4. GET `/api-tokens` for metadata and DELETE `/api-tokens/{id}` to revoke. POST `/auth/logout-all` ends browser sessions. A password reset also revokes personal tokens.
5. For recovery, POST `{"email":"reader@example.org"}` to `/auth/forgot-password`. Copy the single-use code from local Mailpit and POST `token` and a new `password` to `/auth/reset-password` within 15 minutes.
6. DELETE `/users/me` requires the current password in `password`, boolean `confirm` set to true, and the CSRF header. This permanently removes the account and its database records.

## Example exchange

A saved conversation already holds the selected documents. The client sends `POST /messages` with an `Idempotency-Key` header. IDs below are illustrative.

```json
{"conversation_id":"e207cecd-7bfa-488c-a2ae-6bb33a1bba37","question":"How many days carry over?"}
```

Proposed HTTP 202 response

```json
{"id":"af8b7dc3-6a34-4796-8b67-5f4d19932065","status":"queued","events":"/api/v1/messages/af8b7dc3-6a34-4796-8b67-5f4d19932065/events"}
```

## Delivery and failures

- GET `/messages/{id}/events` and `/ingestion-jobs/{id}/events` deliver SSE. Send ordered event IDs and resume with `Last-Event-ID`. Check authorization on reconnect. Emit progress first, then validated answer text and citation metadata. Finish with completed, cancelled or failed. Never replay a temporary chat from persistent storage.
- Scope idempotency keys by owner and operation. Identical retries return the original operation. Reusing a key with different content returns 409. Per-file upload results distinguish queued, duplicate and rejected files.
- Accept `cursor` and `limit`. Return `items` and nullable `next_cursor`. Return a request ID on success and failure.
- Proposed errors include 401 for missing credentials, 403 for missing permission, 404 for inaccessible resources, 409 for conflicting operations, 413 for oversize files, 422 for invalid inputs, 429 for rate limits and 503 for unavailable local inference. Insufficient evidence is a completed refusal.
- Use a stable error shape such as `{"error":{"code":"replacement_pending","message":"A replacement is already processing."},"request_id":"req_demo"}`. See [access rules](../SECURITY.md).
