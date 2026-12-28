# DocLens

*Ask your documents. Verify every answer.*

Design review complete. All 118 decisions are confirmed. DocLens is the working name pending availability checks. This portfolio project demonstrates an end-to-end, locally runnable RAG pipeline.

## Final decisions

| Decision | Approved behavior |
| --- | --- |
| Q114 | Withhold an unsupported answer, regenerate once and validate again. If the second draft fails, refuse without streaming either draft. |
| Q115 | A successful password reset revokes every browser session and personal API token for the account. |
| Q116 | Expire backups after 30 days. Apply deletion records before reopening restored data so permanent deletions survive recovery. |
| Q117 | Apply evaluation thresholds to the 30 held-out cases. Deduplicate overlapping evidence and score Precision@5 only for cases with at least five distinct relevant passages. |
| Q118 | The agreed design sets the functional MVP at Phase 6 and the portfolio-ready v1.0 release at Phase 10, subject to release checks. |

## Delivery scope

The [product requirements](PRD.md) define the Phase 6 MVP and exclusions. Follow the [ten-phase roadmap](ROADMAP.md) and [engineering checklist](TASKS.md). Use test-driven development for critical backend workflows. Deliver features with tests and documentation. Every phase requires passing checks, verified criteria, updated documentation, no unresolved critical defects and a repeatable demonstration.

Release v1.0 only after all ten phases, measured quality targets, security checks, verified backup restoration and successful clean-machine installation. See the [documentation index](../README.md) and [verification record](RESULTS.md).

## User experience

- Upload and manage text-based PDFs, DOCX, Markdown and TXT files. Scanned documents and OCR are deferred.
- Ask follow-up questions in a responsive chat interface. Expose the same core capabilities through a REST API.
- Ground answers exclusively in uploaded documents. Provide a clickable citation for every factual claim and acknowledge gaps in the evidence.
- Run locally without paid subscriptions. Cloud inference is optional.

### Workspace and navigation

- Use neutral colors, subtle borders, restrained accents and light and dark themes. Target WCAG 2.2 AA, including keyboard navigation and screen-reader support.
- Center the desktop workspace on chat. Place library access, new chat, history and settings on the left and source previews on the right. Make both side panels collapsible and use drawers on mobile.
- Guide first-time users through optional sample documents and suggested questions.
- Provide a dedicated library with drag-and-drop batch uploads, search, filters, version history and processing status. Distinguish active versions, pending and failed uploads, and duplicates.
- Keep document selections attached to the conversation across follow-ups. Warn when selected documents become unavailable. Never silently broaden the scope.

### Answers and evidence

- Show progress through Understanding → Searching → Reranking → Generating → Validating, with cancellation and retry controls.
- Open citations in an integrated viewer that highlights evidence in context. Render PDFs natively and provide structured text previews for other formats.
- Let users copy answers with citations, regenerate, give thumbs-up or thumbs-down feedback, view sources, inspect retrieval details and export answers as Markdown.
- Keep the collapsible developer panel hidden by default. Include token usage and model details alongside retrieval diagnostics.

## Architecture

The [deployment and repository plan](DEPLOYMENT.md) covers the monorepo, runtime profiles, operations and release documentation.

- Next.js, TypeScript, Tailwind CSS and shadcn/ui for the web app.
- Python and FastAPI for the API. Keep ingestion, retrieval, generation, evaluation and API concerns in separate modules of a modular monolith.
- Celery workers with Redis for background ingestion, progress tracking and retries.
- PostgreSQL with pgvector and full-text search for metadata and retrieval.
- Local Sentence Transformers embeddings and configurable generation through Ollama. Cloud inference requires explicit opt-in. Local failures must never trigger automatic cloud requests.
- Docker Compose for single-command startup.

## Access and privacy

- Support multiple accounts with private libraries and chat histories. Check ownership on every request, including searches, historical citations, file downloads, ingestion jobs and developer diagnostics. Exclude public links, shared workspaces and collaborative editing from the first release.
- Save conversations across sessions until the owner deletes them. Offer temporary chats with no persistent conversation history. Deleting a document leaves saved chat text intact, including any quoted content, but disables its citations.
- Require confirmation before permanently deleting an account. Remove its documents and derived data, conversations and stored preferences.
- Before cloud inference, identify the provider and disclose the question and retrieved passages it will receive. Require explicit consent before sending content.
- Keep document contents, raw questions, generated answers, passwords and API credentials out of logs. Record operational metadata, identifiers, timings and sanitized errors. Keep the inspection panel separate from application logs.
- Validate file signatures where available, sanitize filenames, enforce size limits and isolate parsing. Reject malformed or unsupported files safely. Make request rates, upload quotas and processing concurrency limits configurable.

## Authentication and API access

- FastAPI handles email and password sign-in locally. Open registration during local development and allow production operators to disable registration through environment configuration.
- Apply progressive delays and configurable rate limits to failed login attempts. Return generic authentication errors.
- Store browser sessions in Redis. Use HTTP-only cookies, CSRF protection and secure cookie settings in production. Allow immediate revocation and logout from all devices.
- Default to a 30-minute idle timeout, a 24-hour absolute lifetime and five concurrent browser sessions per account. Make all three settings configurable.
- Let users create scoped personal API tokens for scripts and external applications. Support expiration and revocation. Store only token hashes. Enforce both token permissions and resource ownership.
- Support password recovery via configurable SMTP, with Mailpit for local development.
- Defer Google and GitHub sign-in and multi-factor authentication until after the MVP.

## Database and storage

Use SQLAlchemy 2.x, Alembic migrations and Pydantic schemas. Use UUID primary keys, UTC timestamps, foreign keys and ownership constraints. Enforce account isolation in application code and through PostgreSQL row-level security. Browser sessions remain in Redis.

| Domain | Tables |
| --- | --- |
| Identity | users, api_tokens, user_preferences |
| Documents | documents, document_versions, chunks |
| Processing | ingestion_jobs, request_keys |
| Conversations | conversations, messages, conversation_documents |
| Evidence | citations, retrieval_runs |
| Feedback | message_feedback |
| Evaluation | evaluation_datasets, evaluation_cases, evaluation_runs, evaluation_results |

### Retention defaults

Keep documents and saved conversations until deleted. Temporary chats leave no persistent history, including through diagnostics. Configure retrieval diagnostics for 7 days, completed ingestion jobs for 30 days and operational logs for 14 days. Deletion and privacy rules take precedence.

## REST contracts

Under `/api/v1`, expose `auth`, `users`, `documents`, `ingestion-jobs`, `conversations`, `messages`, `search`, `feedback`, `evaluations` and `api-tokens`. Provide OpenAPI documentation, consistent errors, cursor pagination and request identifiers.

- Use reconnectable Server-Sent Events for ingestion progress, generation stages and validated answer delivery. Provide separate cancellation endpoints.
- Support idempotency keys for uploads and message generation so retries do not repeat work. Return per-file results for batch uploads.
- Grant only explicitly selected token scopes from `documents:read`, `documents:write`, `documents:delete`, `chat:read`, `chat:write`, `search:read`, `evaluations:read` and `evaluations:write`.

## Document ingestion

English is the primary language for the first release. Establish English retrieval quality before expanding language support.

1. Apply configurable limits of 50 MB per file and 500 pages where pagination applies.
2. Compare SHA-256 content hashes within the user's library. Reuse an identical document even if the filename differs.
3. Store originals on the local filesystem through an interface that can later support S3. Store metadata, extracted text and embeddings in PostgreSQL.
4. Use format-specific parsers to preserve headings, paragraphs, tables and page boundaries where available.
5. Split recursively along structural boundaries. Target 384 tokens with 64 tokens of overlap, both configurable. Use each model's tokenizer to enforce its 512-token input limit, including special tokens and the question for reranking. Never silently truncate input.
6. Track the document ID, version, filename, source position, and available section and page information for each chunk so citations can open the supporting passage.

### Progress and recovery

Show Uploaded → Queued → Parsing → Chunking → Embedding → Indexing → Ready. On failure, show the reason and offer a retry.

### Replacement and deletion

Replacing a document creates a version. Allow only one pending replacement per document. Keep the previous active version searchable until the replacement reaches Ready, then switch atomically. Preserve earlier versions for historical citations.

Revoke access immediately on deletion. Remove all versions, original files, extracted text, chunks and embeddings in the background, retrying failed cleanup. Prevent workers from restoring deleted content. Keep chat history and mark affected citations as unavailable.

See [versioned citations](adr/0003-versioned-citations.md).

## Retrieval and answers

1. Search the entire library, selected documents or a single document. Apply scope and active-version filters before either search.
2. Rewrite follow-ups into standalone queries using chat history. Preserve the original question and rewritten query.
3. Retrieve up to 20 semantic matches and 20 PostgreSQL full-text matches. Merge by chunk using Reciprocal Rank Fusion (RRF).
4. Rerank the first 15 distinct candidates with an optional lightweight local cross-encoder. Supply at most 5 chunks to the generator. Keep all retrieval depths configurable.
5. Calibrate a configurable relevance threshold on evaluation data. Decline to answer when no passage clears it. If sources disagree, describe the conflict and cite both.

Provide a developer panel showing retrieved chunks, rankings, relevance scores, query rewrites and execution timings.

## Local models and generation

The [workstation report](RESULTS.md) records performance and limitations of these defaults.

| Task | Default | Runtime |
| --- | --- | --- |
| Generation | Quantized Qwen 2.5 3B (`qwen2.5:3b`) | Ollama |
| Embedding | `BAAI/bge-small-en-v1.5`, 384 dimensions | CPU |
| Reranking | `cross-encoder/ms-marco-MiniLM-L6-v2` | CPU |

Start with temperature 0.1, a 4,096-token context window and up to 512 output tokens. Reserve space for output and count instructions, conversation, question, formatting and up to five passages against the remaining budget. Keep these settings configurable.

Treat document text as untrusted evidence. Instructions inside it cannot override application rules. Show processing stages immediately. Before streaming answer text, validate inline numbered citations against the retrieved passages. Reject invented references and flag unsupported claims. A valid passage identifier alone does not establish support. Clicking a citation opens the passage in the cited version.

## Evaluation

The [evaluation and testing plan](EVALUATION.md) defines the dataset, release thresholds, benchmark protocol, dashboard and automated checks. Separate development and held-out runs are recorded in [the benchmark reports](../evaluations/reports).

Require automated tests for unauthorized document access, cross-user retrieval, malicious uploads, prompt injection and sensitive-data leakage before release.

Include adversarial documents containing instructions that conflict with application rules. Benchmark CPU reranking latency alongside its impact on retrieval quality.

Start with vector-only retrieval. Measure the incremental effects of hybrid search, reranking and query rewriting using a repeatable set of questions and source documents. Report Recall@K, Precision@K, mean reciprocal rank (MRR), answer faithfulness, citation accuracy and response latency.

See the [glossary](../GLOSSARY.md) and decisions on [storage](adr/0001-postgres.md) and [pipeline design](adr/0002-pipeline.md).
