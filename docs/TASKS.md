# Engineering checklist

Apply the [phase completion rules](ROADMAP.md#completion-rules) to each section. Phases 1 and 2 have local implementations. Full container smoke verification and a hosted CI run remain pending.

## 1. Foundation

- [x] Scaffold the [monorepo](DEPLOYMENT.md), lock Python and JavaScript dependencies and validate environment settings.
- [x] Configure Compose, host Ollama connectivity, native development, health checks and GPU-independent CI.
- [ ] Verify the Compose smoke job on a Docker host and confirm passing pull request checks.

## 2. Accounts and storage

- [x] Migrate the [schema](DATABASE.md) and test owner isolation across requests, workers and pooled connections.
- [x] Implement registration, sessions, recovery, personal tokens, limits, preferences and confirmed account deletion.
- [x] Verify the password reset flow through a disposable local Mailpit inbox.
- [ ] Run the Docker-backed CI suite on a Docker host.

## 3. Ingestion

- [ ] Validate and deduplicate batch uploads, store originals and queue isolated parsing for all four formats.
- [ ] Preserve source positions, enforce model input budgets, embed chunks and publish versions atomically.
- [ ] Test retry, cancellation, reconnect, replacement conflicts and deletion during indexing.

## 4. Retrieval baseline

- [ ] Label 100 cases, freeze 30 held-out cases and version data with source documents.
- [ ] Add the pgvector embedding column and implement scoped V1 retrieval, calibrate refusal on development cases and record baseline metrics.

## 5. Grounded answers

- [ ] Integrate local generation, enforce prompt budgets and buffer drafts until evidence checks complete.
- [ ] Implement refusal, conflicting evidence, versioned citations, retries and validated SSE delivery.

## 6. Web MVP

- [ ] Build sign-in, library, progress, scope selection, saved and temporary chats and accessible source previews.
- [ ] Exercise the full upload-to-citation journey on desktop and mobile, including stale selections.

## 7. Retrieval improvements

- [ ] Add lexical retrieval, rank fusion, CPU reranking and standalone follow-up rewriting behind configuration switches.
- [ ] Implement developer inspection and compare V1–V4 on the development split.
- [ ] Add optional cloud inference with explicit disclosure and consent. Test local failure without external transmission.

## 8. Evaluation and user controls

- [ ] Build the evaluation runner, dashboard, failed-case drill-down and latency comparisons.
- [ ] Complete answer feedback, regeneration, export, themes and optional sample onboarding.

## 9. Release verification

- [ ] Run security, accessibility, load and failure tests. Verify all runtime profiles, monitoring and retention.
- [ ] Verify backups and restoration. Measure cold and warm runs and evaluate the frozen configuration on held-out cases.
- [ ] Record failed targets, correct defects and document any retesting before release.

## 10. Distribution

- [ ] Verify clean-machine setup and complete installation, troubleshooting, OpenAPI and diagram documentation.
- [ ] Attach measured results, screenshots, demo walkthrough and trade-offs. Run release checks and prepare the version and changelog.
