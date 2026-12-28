# Testing strategy

For critical backend behavior, reproduce the expected result with a failing test, implement the smallest working change and refactor while keeping the test green. Maintain at least 80% backend line coverage. Coverage alone cannot satisfy the release checks.

## Verification matrix

| Layer | Tool | Required evidence |
| --- | --- | --- |
| Units | pytest | Chunk coordinates, token limits, rank fusion, citation mapping, refusal and redaction |
| API | HTTPX and pytest | Ownership, scopes, session expiry, idempotent retries, partial batches and stream cancellation |
| Persistence | Testcontainers | PostgreSQL policies, migrations, vector search, worker races and atomic replacement |
| UI | Vitest | Selection warnings, progress, retry, temporary mode and unavailable links |
| End-to-end | Playwright | Two independent accounts, upload through cited answer, replacement and deletion |
| Accessibility | axe-core and manual checks | Keyboard navigation, screen-reader flow, focus restoration and WCAG 2.2 AA review |
| Performance | Locust and benchmark runner | Cold and warm latency, throughput, memory, saturation and recovery |

## Phase 2 integration tests

Run `uv run python -m pytest -q` with Docker to start temporary PostgreSQL and Redis containers. Without Docker, `uv run python scripts/test_native.py -q` starts a temporary password-protected PostgreSQL cluster and a loopback Redis instance on dynamically assigned ports. It requires PostgreSQL 17 tools (`initdb`, `pg_ctl`) and `redis-server` on PATH or portable Windows builds under the ignored `.tools` directory. Run as a non-root user.

Both paths create a disposable database, upgrade, downgrade and reapply migrations before exercising the API. The tests use real database and Redis connections. One test captures SMTP with a test double. A second sends a reset code to a disposable Mailpit instance and uses it to change the password. The native runner skips that second test if Mailpit is missing. The [two-account demo](../scripts/demo_accounts.py) also runs against the actual HTTP service in the Compose smoke job.

Coverage includes sign-in, CSRF, rate limiting, idle and absolute expiry, session eviction, single-use reset codes, revoked and expired tokens, preference updates, deletion, read isolation, blocked writes, cross-owner references, worker transactions and pooled connection reuse.

## High-risk scenarios

1. Account B requests account A’s source through search, a direct URL, historical citations, reconnect and diagnostics. No source metadata or content may cross accounts.
2. Replace a ready version while asking questions. Fail the replacement, retry it, then delete during indexing. The first failure preserves the original and deletion prevents any later activation.
3. Test embedded instructions, invented references and real references attached to unsupported claims. For an unsupported draft, test both a successful correction and two consecutive failures. Assert exactly one regeneration, refusal on repeated failure and no unverified text in SSE events.
4. Interrupt local inference. Verify no automatic provider request. Exit a temporary conversation and check persistent history, diagnostics and logs.
5. Back up a library, permanently delete a document and restore the older snapshot in isolation. Apply deletion records and verify that the deleted file and its search results stay absent while surviving citations still work. Test expiry at 30 days.
6. Reset a password with multiple active sessions and tokens. Verify all prior credentials for that account stop working and another account remains unaffected.
7. Score overlapping chunks for one passage only once. Confirm four distinct relevant passages exclude a case from Precision@5 and five include it.

## Execution and reporting

Run GitHub Actions on each pull request with Ruff, mypy, ESLint, TypeScript checks and automated tests using deterministic model substitutes. Run real-model evaluations separately. Record code revision, model versions, dataset revision, hardware, configuration and cold or warm state with results.

Follow the [evaluation plan](EVALUATION.md) for category counts and thresholds. Keep held-out cases out of calibration. Report raw numerator and denominator alongside rates, including categories with no eligible cases. Do not present an unmeasured metric as a pass.
