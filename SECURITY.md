# DocLens security requirements

Phase 2 implements account access and database isolation. Upload, retrieval and generation controls remain planned. No independent security audit has been performed.

Passwords use Argon2id. Personal token secrets and reset codes are stored as digests. Redis holds session digests with idle and absolute expiry. Set `PRODUCTION=true` for HTTPS-only session cookies and SMTP STARTTLS. Development defaults assume loopback access and Mailpit. Set `REGISTRATION_OPEN=false` to close registration. Login, registration and recovery requests have a per-address, per-route limit of 30 per minute by default.

Keep the migration owner isolated from the runtime. The Compose API and worker receive only the restricted role credentials. Never expose database or Redis access to clients. The application is responsible for setting trusted transaction identity. See [database access](docs/DATABASE.md#phase-2-access-model).

## Access boundaries

- Check ownership on every route, stream reconnect, download, queued job and historical preview. Constrain both searches before ranking. Verify database row-level isolation separately from application checks.
- Limit browser sessions to five by default. Enforce 30 minutes idle and 24 hours absolute expiry in Redis. Protect state changes against CSRF. Use HTTP-only cookies with secure production settings. Support immediate logout and logout everywhere.
- Apply progressive login delays, configurable limits and generic errors. Use configurable SMTP with Mailpit in development. On successful password reset, revoke all browser sessions and personal API tokens for that account.
- Store only hashes of personal tokens and check revocation, expiry and [allowed scopes](docs/SPEC.md#rest-contracts). Proposed policy reserves account and token administration for browser sessions. Require document permissions independently of chat access before exposing original files.

## Data handling

| Threat | Required behavior |
| --- | --- |
| Malformed file or unsafe filename | Enforce limits and format checks, sanitize names, isolate parsers and constrain concurrent jobs |
| Instructions embedded in evidence | Treat passages as data, validate citations and test adversarial documents |
| Unintended external transmission | Default to local processing. Show provider, question and passages before consent. Never fall back automatically |
| Diagnostic disclosure | Keep credentials, document text, questions and answers out of logs. Restrict diagnostics to owners and expire them |
| Temporary chat persistence | Check history, diagnostics, logs, job payloads and replay behavior for retained content |
| Deleted data returning | Revoke access immediately, retry cleanup and prevent stale workers from republishing. Expire backups after 30 days and apply deletion records before restored data becomes accessible. |

Account deletion requires confirmation and removes the account’s documents, derived data, conversations and preferences. Document deletion alone preserves saved chat text, which may quote the document. Explain this distinction before deletion.

## Verification

Run the [isolation and privacy tests](docs/TESTING.md) before release. Any demonstrated cross-user disclosure blocks release. Use synthetic accounts and sanitized evidence for defect reports.
