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

On a memory-constrained workstation, stop the native supervisor before running integration tests. They start their own database and Redis services, load separate retrieval models and need no generation server. In one run alongside the CPU generator, Windows reported an allocation failure and three tests failed. The isolated rerun passed all 58 tests with 90.97% backend coverage.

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

Run GitHub Actions on each public pull request with Ruff, mypy, ESLint, TypeScript and tests. CI uses actual ONNX models on CPU and deterministic generator substitutes. The Linux smoke job starts the full Compose stack, reads the Grafana dashboard, checks a Prometheus scrape and runs Chromium at two viewport sizes without needing an Ollama server. Standard public runners are [free under GitHub's rules](https://docs.github.com/en/billing/concepts/product-billing/github-actions). The workflow disables hosted caches and skips private repositories to avoid metered runs.

Follow the [evaluation plan](EVALUATION.md) for category counts and thresholds. Keep held-out cases out of calibration. Report raw numerator and denominator alongside rates, including categories with no eligible cases. Do not present an unmeasured metric as a pass.

## Run the browser checks

Start [the native workstation](DEPLOYMENT.md#native-workstation) with the local model available. Use the default local-only configuration with registration enabled. The browser harness creates and removes a synthetic account on each run.

```sh
uv run playwright install --only-shell chromium
uv run python -m scripts.browser
uv run python -m scripts.browser --mobile
```

Add `--without-generation` for the smaller CI path. The full path tests keyboard activation and focus return, follow-up resolution, a historical version after replacement, stale selection blocking and a temporary conversation. It checks for client errors, horizontal overflow and axe violations on 13 screens per viewport. Screenshots are saved under `data/screenshots`. Automated checks and keyboard exercises do not replace a human screen-reader assessment.

## Measure locally

Use only a dedicated local instance. The cold-start command unloads its configured local model first. Run each test separately. The load scenario creates four accounts with unique document markers and removes the accounts on exit.

```sh
uv run python -m scripts.performance --cold --runs 15 --output data/performance.json
uv run locust -f scripts/load.py --headless -u 4 -r 1 -t 45s --stop-timeout 15 --only-summary --csv data/load --host http://127.0.0.1:8000
```

For a fresh-directory installation check run `uv run python -m scripts.clean_check` in a Git checkout with the native toolchain on PATH. It uses a new environment, new database, generated credentials, fresh model files and a production frontend build. The Linux GitHub Actions job independently checks deployment on a fresh runner.

## Check release evidence

```sh
uv run python -m scripts.openapi --check
uv run python -m scripts.release --candidate
uv run python -m scripts.review --check
uv run python -m scripts.distribution --check
uv run python -m scripts.release
```

The candidate check validates the version, pipeline and dataset identities, recomputed case scores, category summaries, required model digest, V4 targets, response budgets and the Locust result. The full check also requires the local [review record](REVIEW.md#recording-the-review). It intentionally remains private. Use the [recovery drill](RECOVERY.md#retention-and-drill) to reproduce deletion and restore checks.

From a Git checkout, `uv run python -m scripts.distribution` builds a source ZIP from the current commit in `data/distribution` and writes its SHA-256 sidecar. The archive check verifies internal Markdown file links and rejects environment files, credentials from the current settings, private data directories, model weights, symlinks and unrecognized file types. Review new source files before publication. The check cannot detect every possible secret.
