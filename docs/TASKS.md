# Engineering checklist

The ten phases shipped in [v1.0.0](https://github.com/Saurav220/DocLens/releases/tag/v1.0.0) after [PR #1](https://github.com/Saurav220/DocLens/pull/1) merged into main. The [completion rules](ROADMAP.md#completion-rules) cover code, tests, documentation and a repeatable demonstration. See the [changelog](../CHANGELOG.md) for subsequent work.

## Verification record

| Area | Reproduction and results |
| --- | --- |
| Fresh Linux host | [Passing run](https://github.com/Saurav220/DocLens/actions/runs/52258575130) with Testcontainers, web build, Compose, model file access, Chromium, Prometheus, Grafana and an evaluation container |
| Windows | [Native launch](DEPLOYMENT.md#native-workstation), fresh-directory installation, standard, lite, development, evaluation and database-only startup |
| Browser | [Walkthrough](DEMO.md) covering versioned citations, follow-ups, private selections, temporary history, keyboard focus and 13 axe scans at each of two sizes |
| Isolation and recovery | [Security checks](../SECURITY.md), [restore drill](RECOVERY.md) and [four-reader load run](../evaluations/reports/load.csv) |
| Quality and performance | [Eight reports](RESULTS.md), [30-case review](REVIEW.md) and separate CPU and GPU measurements |
| Distribution | [Release checks](TESTING.md#check-release-evidence), [OpenAPI](openapi.json), [changelog](../CHANGELOG.md) and verified source archive |

The held-out review accepted two declined answerable questions and one incomplete list. Automated accessibility tests do not establish full WCAG conformance. No paid inference or external model evaluation was run.

## 1. Foundation

- [x] Scaffold the [monorepo](DEPLOYMENT.md), lock Python and JavaScript dependencies and validate environment settings.
- [x] Configure Compose, host Ollama connectivity, native development, health checks and GPU-independent CI.
- [x] Verify the Compose smoke job on a Docker host and confirm passing pull request checks.

## 2. Accounts and storage

- [x] Migrate the [schema](DATABASE.md) and test owner isolation across requests, workers and pooled connections.
- [x] Implement registration, sessions, recovery, personal tokens, limits, preferences and confirmed account deletion.
- [x] Verify the password reset flow through a disposable local Mailpit inbox.
- [x] Run the Docker-backed CI suite on a Docker host.

## 3. Ingestion

- [x] Validate and deduplicate batch uploads, store originals and queue isolated parsing for all four formats.
- [x] Preserve source positions, enforce model input budgets, embed chunks and publish versions atomically.
- [x] Test retry, cancellation, reconnect, replacement conflicts and deletion during indexing.

## 4. Retrieval baseline

- [x] Label 100 cases, freeze 30 held-out cases and version data with source documents.
- [x] Add the pgvector embedding column and implement scoped V1 retrieval, calibrate refusal on development cases and record baseline metrics.

## 5. Grounded answers

- [x] Integrate local generation, enforce prompt budgets and buffer drafts until evidence checks complete.
- [x] Implement refusal, conflicting evidence, versioned citations, retries and validated SSE delivery.

## 6. Web MVP

- [x] Build sign-in, library, progress, scope selection, saved and temporary chats and accessible source previews.
- [x] Exercise the full upload-to-citation journey on desktop and mobile, including stale selections.

## 7. Retrieval improvements

- [x] Add lexical retrieval, rank fusion, CPU reranking and standalone follow-up rewriting behind configuration switches.
- [x] Implement developer inspection and compare V1–V4 on the development split.
- [x] Add optional cloud inference with explicit disclosure and consent. Test local failure without external transmission.

## 8. Evaluation and user controls

- [x] Build the evaluation runner, dashboard, failed-case drill-down and latency comparisons.
- [x] Complete answer feedback, regeneration, export, themes and optional sample onboarding.

## 9. Release verification

- [x] Run security, accessibility, load and failure tests. Verify all runtime profiles, monitoring and retention.
- [x] Verify backups and restoration. Measure cold and warm runs and evaluate the frozen configuration on held-out cases.
- [x] Record failed targets, correct defects and document any retesting before release.

## 10. Distribution

- [x] Verify clean-machine setup and complete installation, troubleshooting, OpenAPI and diagram documentation.
- [x] Attach measured results, screenshots, demo walkthrough and trade-offs. Run release checks and prepare the version and changelog.
