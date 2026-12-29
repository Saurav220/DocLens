# How DocLens was built

**Start with a question you can check by hand.** Open the [sample guide in client.ts](../apps/web/app/client.ts) and find “The round trip is 8.4 kilometers and takes about four hours.” Now imagine someone asks **How long is the Ridge Trail?** The sentence that answers them never mentions the trail by name. How does DocLens find it, and how does a click on [1] take them back to the right place?

That small puzzle explains most of this codebase. The heading and surrounding text help search find the passage. A model picks a sentence inside it. The server copies the sentence and records where it came from. You can follow the whole lesson from source and saved results without installing a model.

[See the finished interaction](DEMO.md) · [Look up a term](../GLOSSARY.md) · [Read the architecture decisions](ARCHITECTURE.md)

## The build story

The original project conversation began with a one-line brief to answer questions using documents with source citations. The design discussion grew to 118 confirmed decisions, captured in the [specification](SPEC.md) and supporting documents. Three are especially helpful when reading the code.

- **Q10** put documents, full-text search and vectors in PostgreSQL. A query can check ownership and the active revision while ranking passages. Both search methods compete for the same database resources. [Decision 1](adr/0001-postgres.md)
- **Q11** kept the pipeline stages explicit in Python. You can call search without asking a language model anything. This also lets you measure one stage at a time. [Decision 2](adr/0002-pipeline.md)
- **A citation belongs to a revision.** Replacing the guide should change tomorrow’s answers without silently changing yesterday’s evidence. [Decision 3](adr/0003-versioned-citations.md)

The thread records separate foundation and account milestones. A later progress check found most of phases 1–8 in place while quality and release checks remained open. [PR #1](https://github.com/Saurav220/DocLens/pull/1) merged and [v1.0.0 shipped](https://github.com/Saurav220/DocLens/releases/tag/v1.0.0). The [engineering checklist](TASKS.md) links each phase to its verification record.

The order below follows the [roadmap](ROADMAP.md). Git bundles much of the implementation in `92c0a87`. The later commits are particularly useful for learning how a working prototype became a release. The stories are reconstructed for teaching. **Points are my estimates of relative effort and uncertainty** across each group of features. Five means a bounded integration, eight means several cooperating parts, and thirteen means substantial coordination or tricky failure cases. They are neither recorded sprint data nor hours.

| Phase | Story in one line | Points | What you can demonstrate |
|---|---|---:|---|
| [1](#1-foundation) | Diagnose startup | 5 | Tell which dependency failed |
| [2](#2-private-libraries) | Keep my files private | 8 | Deny access across accounts |
| [3](#3-ingestion) | Replace a guide safely | 13 | Continue searching during an update |
| [4](#4-vector-search) | Find a passage by meaning | 8 | Return ranked text without generation |
| [5](#5-grounded-answers) | Verify the answer | 13 | Quote, decline or show disagreement |
| [6](#6-web-mvp) | Complete the journey in a browser | 8 | Reopen a chat and check its source |
| [7](#7-better-retrieval) | Understand names and follow-ups | 13 | Explain why the ranking changed |
| [8](#8-evaluation) | Diagnose a bad answer | 8 | Locate the stage that lost evidence |
| [9](#9-release-verification) | Survive faults and recovery | 13 | Restore without reviving deletions |
| [10](#10-distribution) | Reproduce the release | 5 | Check the package outside the working tree |

## The two flows to remember

RAG means **retrieval-augmented generation**. DocLens prepares a searchable library ahead of time. Each question then brings a small selection of text to the model. Uploading the guide changes the index. The model weights stay the same.

```mermaid
flowchart TD
  A[Upload guide] --> B[FastAPI stores original and job]
  B --> C[Redis queue to Celery worker]
  C --> D[Parse and split with offsets]
  D --> E[Embed passages on CPU]
  E --> F[(PostgreSQL active version and chunks)]
  G[Question and selected documents] --> H[Check scope and resolve follow-up]
  H --> I[Retrieve and rank]
  F --> I
  I --> J{Usable sentences?}
  J -->|No| K[Decline]
  J -->|Yes| L[Local model selects sentence IDs]
  L --> M[Server validates selection]
  M -->|Accepted quotes| N[Answer and versioned citations]
  M -->|Refusal or exhausted retry| K
  N --> O[Open original passage]
```

For a first reading, follow **3 → 4 → 5 → 6**. Then read **1–2** for the infrastructure that makes the journey private, and **7–10** for the experiments and release. Each checkpoint has an answer you can reveal.

## 1. Foundation

**Story** · As a developer, I want to know why the app cannot serve requests before debugging the AI.

**Features and flow** · Locked Python and JavaScript dependencies, Compose services, migrations and automated checks. Start the services → prepare the schema → start the API and worker → probe the API. [compose.yaml](../compose.yaml) describes what runs together. [ci.yml](../.github/workflows/ci.yml) describes what a fresh runner checks.

Read [main.py](../apps/api/main.py) from `live` to `ready` to `model_status`. Liveness asks whether FastAPI can respond. Readiness probes PostgreSQL and Redis. Ollama has a separate check because the library and search remain useful without generation.

<details>
<summary>Checkpoint · Redis stops while FastAPI stays up. Which check should fail?</summary>

Readiness returns 503. Liveness can still return 200. Compare the assertions in [test_cache_down and test_live_without_dependencies](../tests/test_foundation.py). A single green status light would hide this distinction.

</details>

## 2. Private libraries

**Story** · As a reader, I want my guide to stay private even if someone knows its document ID.

**Features and flow** · Registration, sign-in, password recovery, sessions, scoped API tokens and database row policies. [accounts.py](../apps/api/accounts.py) authenticates the reader → [sessions.py](../apps/api/sessions.py) identifies the caller on later requests → [database.py](../apps/api/database.py) binds the owner to the transaction → PostgreSQL applies row policies. The worker establishes its own context in [owner_transaction](../workers/app.py).

Authentication answers “Who is asking?” Authorization answers “May this person read this guide?” Selecting files narrows that permission further. A valid login alone cannot make another reader’s files searchable.

<details>
<summary>Checkpoint · Why does bind_owner set the owner only for the transaction?</summary>

The connection can return to a pool and serve a different user. The last argument of the SQL call to `set_config` makes that setting local to the transaction. [The isolation test](../tests/test_isolation.py) exercises connection reuse and worker access. See the [database layout](DATABASE.md) for the policies.

</details>

## 3. Ingestion

**Story** · As a guide author, I want to replace a file while readers can still search the previous edition.

**Features and flow** · PDF, DOCX, Markdown and TXT uploads, duplicate detection, status updates, retry and cancellation. Trace one guide through these functions.

1. [documents.upload](../apps/api/documents.py) checks the file and hash, stores the original and schedules work. A job ID lets the browser follow progress without waiting for parsing.
2. [ingest](../workers/ingestion.py) moves through `queued → parsing → chunking → embedding → indexing → ready`. The worker checks the attempt number so obsolete work can stop.
3. [extract and split](../packages/rag/chunks.py) turn pages into passages with positions. Overlap gives a sentence near a boundary some surrounding context. A scanned page without searchable text needs external OCR.
4. [embed](../packages/rag/models.py) represents each passage as numbers. The frozen settings target 384 tokens per chunk with 64 tokens of overlap. The vector has 384 coordinates. The repeated number is coincidental. One measures input length, the other measures representation size.
5. Back in `ingest`, find `FOR UPDATE` and then `active_version_id`. The worker checks the document and job again, writes chunks and extracted text, changes the active pointer and marks the job ready in one database transaction.

**Draw the data model.** A document is the continuing identity of the guide. Each version is one edition. Each chunk belongs to one edition. A citation can therefore point to the exact edition even after the document’s active pointer changes.

<details>
<summary>Checkpoint · Version 2 fails during embedding. What should a new search see?</summary>

Version 1. The worker never reached the transaction that switches the pointer. Read [test_version_switch_failure_retry_and_cancel and test_delete_before_publish](../tests/test_versions.py) to see why both failure and deletion matter.

</details>

## 4. Vector search

**Story** · As a hiker, I want a distance question to find a passage that says “round trip” even if I use different words.

**Features and flow** · V1 is the baseline. Open [retrieve](../packages/rag/search.py) and mentally set `pipeline=1`. Check the selection → embed the question using the same encoder as the passages → compare vectors with pgvector → apply the similarity cutoff → keep up to five matches. Ignore the branches guarded by versions 2 and 3 on this pass.

Look at `SCOPED` before looking at scores. It joins chunks to the active version and filters by owner, selection, readiness and deletion. Only then does distance matter. The expression `1 - (embedding <=> vector)` converts cosine distance to similarity. For example, a distance of 0.18 gives a similarity of 0.82. That number measures closeness, not the probability that an answer is true.

The team labeled 100 fictional questions. Seventy development cases let the team tune search. Thirty were set aside to test the frozen choices later. [Evaluation protocol](EVALUATION.md)

<details>
<summary>Checkpoint · The most similar passage belongs to an unselected file. Should it appear at rank two?</summary>

It should never enter the candidate set. Find the document ID condition in `SCOPED` and compare it with [test_search_respects_selection_and_owner](../tests/test_search.py). If the right guide is excluded, changing the model cannot fix that selection.

</details>

## 5. Grounded answers

**Story** · As a reader, I want to check an answer against the exact words in my guide and know when the evidence runs out.

**Features and flow** · [chats.ask and submit](../apps/api/chats.py) accept the question → [generation.generate](../apps/api/generation.py) coordinates search → [answers.prepare](../packages/rag/answers.py) turns passages into numbered sentence options → `complete` asks local Qwen for a selection → `draft` checks it and assembles quotations.

Imagine that the following two sentences survive filtering. The option numbers here are illustrative.

| Option | Source text |
|---|---|
| 1 | The Ridge Trail starts at Pine Creek and climbs through a forest of mountain hemlock. |
| 2 | The round trip is 8.4 kilometers and takes about four hours. |

For “How long is the Ridge Trail?” a valid model response could be `{"answerable":true,"conflict":false,"sentences":[2]}`. The reader sees **The round trip is 8.4 kilometers and takes about four hours. [1]**

Why did 2 become 1? Two identifies the option in the prompt. One identifies the first citation in this answer. The server copies the selected text. Its start offset is the chunk’s position plus the sentence’s position inside the chunk, adjusted for whitespace. The end is the start plus the quote length. Those coordinates and the version ID let the UI highlight the original.

| Condition | Behavior to find in draft |
|---|---|
| No usable options | Decline before calling the model |
| Valid selection with no IDs or an explicit negative answer | Decline immediately |
| Out-of-range ID or malformed selection | Try once more, then decline if still invalid |
| Conflict detected | Require evidence from at least two documents before presenting disagreement |

<details>
<summary>Checkpoint · What would happen if the model selected sentence 99?</summary>

With only two options, validation rejects the selection. No unverified quote reaches the reader. Read [the invalid-reference test](../tests/test_answers.py). Then inspect [review case 08](REVIEW.md), where two documents actually give different receipt deadlines. The answer shows both figures.

</details>

## 6. Web MVP

**Story** · As a reader, I want to upload, ask, open a source and return to a saved conversation without calling the API by hand.

**Features and flow** · [Library](../apps/web/app/library.tsx) shows uploads and progress → [workspace.submit](../apps/web/app/workspace.tsx) calls `thread.send` → [thread.ts](../apps/web/app/thread.ts) dispatches the message and opens an `EventSource` → [chats.events](../apps/api/chats.py) delivers server-sent events → [reply.tsx](../apps/web/app/reply.tsx) renders the answer → `openSource` in the workspace shows the evidence.

A progress event can say “searching” before any quote is safe to show. The server buffers the selection until checks finish. Saved conversations persist in the database. Temporary conversation state lives in one API process and disappears on restart.

**Try the MVP.** Follow the [demo](DEMO.md) through the first citation. Press Enter on the citation and Escape in the preview. Focus should return to the same number. Commit `b374703` fixed that behavior on desktop and mobile. The follow-up rewrite in the current demo belongs to phase 7.

<details>
<summary>Checkpoint · After a successful replacement, should the old citation open version 2?</summary>

It should still refer to version 1 while that source remains available. A fresh search uses version 2. Read [the chat tests](../tests/test_chat.py) for the difference between an old citation and a stale selection. This completes the roadmap’s minimum viable product.

</details>

## 7. Better retrieval

**Story** · As a reader, I want “What is the best time to visit it?” to keep the Ridge Trail as the subject and change the question from distance to season.

**Features and flow** · Read [search.py](../packages/rag/search.py) again, this time with all the branches enabled. The versions below are cumulative. These are the [recorded held-out measurements](RESULTS.md), in build order.

| Version | What it adds | Recall@5 | Median retrieval |
|---|---|---:|---:|
| V1 | Vector similarity for meaning | 77.2% | 11 ms |
| V2 | Keyword search for exact terms, then merge rankings | 82.0% | 14 ms |
| V3 | Score question and passage together, prioritize named comparisons | 91.2% | 128 ms |
| V4 | Resolve follow-up subjects before looking up passages | 99.2% | 118 ms |

**Run order differs from build order.** V4 first calls `rewrite`. The [follow-up test](../tests/test_search.py) shows the exact result, “What is the best time to visit the Ridge Trail?” The rule carries the subject forward and drops the old request for distance. Ambiguous pronouns can still fool it.

Search then takes up to 20 semantic and 20 keyword hits. Reciprocal rank fusion gives a passage at rank *r* a contribution of `1 / (60 + r)` from each list. A passage ranked second in both scores about 0.0323. A passage first in just one scores about 0.0164. Agreement can outweigh one high rank.

A CPU cross-encoder reads the query together with each of up to 15 candidates. `rank_passages` gives named sources priority for explicit comparisons. The similarity threshold still applies before returning up to five passages. Commit `3553783` captures the comparison change and benchmark freeze.

**A separate user choice** controls optional cloud inference. Trace [cloud_preview and consume](../apps/api/chats.py) and the digest check in [generate](../apps/api/generation.py). Preview and consent need to match the evidence actually sent. [Consent tests](../tests/test_consent.py) cover this boundary.

<details>
<summary>Checkpoint · Why can a better reranker still miss a crucial page?</summary>

It can only rescore the candidates it receives. Inspect scope, the rewritten query and both initial lists before tuning the reranker. The V3 and V4 timings are observations from these runs. They do not establish that rewriting makes lookup faster.

</details>

## 8. Evaluation

**Story** · As a developer, I want to explain a poor answer before deciding which component to change.

**Features and flow** · [runner.benchmark](../evaluations/runner.py) runs labeled cases → `hits`, `measure` and `summarize` compare results with expected evidence → [evaluation API](../apps/api/evaluations.py) and [dashboard](../apps/web/app/dashboard.tsx) expose results and case details. The workspace also offers feedback, regeneration, Markdown export, themes and sample onboarding. Reader feedback and labeled benchmark answers serve different purposes.

**Read one failure like an engineer.** Open the [V4 report](../evaluations/reports/heldout-v4.json) and search for `beacon-hill-04`. Compare `expected_sources`, `sources`, `references` and `scores`, in that order.

| Question to ask | What case 04 shows |
|---|---|
| Did search find all required passages in the top five? | Four of five. Recall is 0.8. Entry extension 330 is missing. |
| Was there a relevant result near the top? | The first result was relevant. Reciprocal rank is 1. |
| Can we trust the quotations? | All four returned quotes match. Citation accuracy is 1. |
| Did the reader get everything requested? | Four of five extensions. Completeness is 0.8. |

For contrast, [case 25](REVIEW.md) asks about wheelchair access at Polar Ridge. Search found the passage about West Chalet, yet the model declined. Inspect the options passed to the model and its selection before changing search. Case 19 is another supported refusal.

<details>
<summary>Checkpoint · How can 99.2% Recall@5 coexist with only 22 fully answered questions?</summary>

Recall averages the share of required passages retrieved per supported question. Here, 24 perfect retrievals and one 0.8 give 24.8 / 25. Two supported questions were declined and one list was incomplete. That leaves 22 complete answers. All five unsupported questions were declined, a small sample from a synthetic English corpus. [Results and denominators](RESULTS.md)

</details>

## 9. Release verification

**Story** · As an operator, I want recovery to preserve the reader’s decision to delete a document.

**Features and flow** · Imagine a snapshot on Monday, a deletion on Tuesday and a restore on Wednesday. Monday’s snapshot alone cannot know what happened on Tuesday. [backups.verify and restore](../scripts/backups.py) check the snapshot and use a separate current deletion ledger during recovery. The [recovery drill](RECOVERY.md) explains the offline procedure. Read it without running a restore on your working library.

The maintenance and monitoring work also covered load, error paths, retention, accessibility and cold versus warm performance. See [load.py](../scripts/load.py), [maintenance.py](../scripts/maintenance.py) and [the verification record](TASKS.md). Two concrete fixes show what testing uncovered.

- `e5ef268` rejects stale or changing deletion records. A valid old snapshot can still be unsafe to restore.
- `8417237` enforces local-only behavior when a cloud provider is unavailable. A provider failure must preserve the user’s data-sharing choice.

<details>
<summary>Checkpoint · Is a successful backup checksum enough to prove recovery works?</summary>

It tells you about file integrity. You still need to test what becomes visible after restoration. Trace [test_backup_roundtrip_and_post_snapshot_deletions](../tests/test_backup.py) and identify the assertion that protects Tuesday’s deletion.

</details>

## 10. Distribution

**Story** · As someone opening the project on a fresh machine, I want documented setup, a working sample and a way to check what I downloaded.

**Features and flow** · [Bootstrap](../scripts/bootstrap.py) prepares local configuration → [deployment instructions](DEPLOYMENT.md) start the stack → [demo](DEMO.md) verifies a cited answer. On the publisher’s side, [release checks](../scripts/release.py) review evidence and [distribution.py](../scripts/distribution.py) checks the source archive. The [API contract](openapi.json), [changelog](../CHANGELOG.md) and results travel with the source.

The history shows why this phase exists. Commit `86e20e0` fixed container access to model assets and Linux type checking. Commit `1751ff3` added archive validation and offline database recovery. Documentation followed in `7bb5e79`, then the merge in `bec94fc`. A machine with cached assets and local settings can conceal packaging mistakes.

<details>
<summary>Checkpoint · Why check documentation links inside the ZIP if they work in the repository?</summary>

A file can exist locally and be omitted from the archive. [Distribution tests](../tests/test_distribution.py) check that case alongside unexpected local files and secrets.

</details>

## Your first independent code review

Try these without opening the answers above. For each symptom, name the first function you would inspect and what evidence would change your mind.

1. The guide is visible in the library but no question finds it.
2. The first answer is correct. The follow-up returns visitor center hours.
3. The answer text is correct but the highlight starts ten characters late.
4. Five requested items produce four accurate quotations.

<details>
<summary>Compare your reasoning</summary>

1. Check the job stage and active pointer in `ingest`. If ready, examine `validate_scope`, `SCOPED` and the similarity cutoff in `retrieve`.
2. Inspect the actual query from `rewrite`. If it already names the trail, compare the ranked passages and sentence options.
3. Check the version first. Compare `prepare` offsets with the extracted text slice. If the slice is correct, inspect the preview rendering. If the whole chunk is shifted, trace `split`.
4. Compare expected sources to retrieved passages. Missing source means investigate search. If all five arrived, check sentence filtering, prompt budget and selection.

</details>

**Teach it back.** Explain why a new answer can cite version 2 while an old answer still opens version 1. Then explain why both answers could contain accurate quotes and still disappoint the reader. If you can answer those two questions, you understand the connection between storage, retrieval, generation and evaluation.
