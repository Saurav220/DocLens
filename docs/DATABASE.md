# Database design

Four [Alembic migrations](../migrations/versions) define 18 application tables. Migration 0003 adds vector embeddings, version processing history and request replay. Migration 0004 adds resumable answer stages and failure codes. The database uses an exact cosine search over owner-scoped active versions alongside an English full-text index.

## Phase 2 access model

Run `uv run alembic upgrade head` against a dedicated PostgreSQL 17 database using the bootstrap owner. Compose runs this automatically. Migration 0001 provisions the cluster role `doclens_app` once. Keep its original password when reusing a cluster. Database downgrades remove application tables but retain the cluster role.

Requests and workers use the unprivileged role. PostgreSQL policies compare the row owner with the transaction-local `doclens.owner` value. Missing context yields no private rows. The login and recovery lookup function returns only an account ID by normalized email. Account routes still verify credentials. Application code must authenticate the owner before granting access and never accept a client-supplied owner setting.

Use [bind_owner](../apps/api/database.py) once per transaction. Background tasks use [owner_transaction](../workers/app.py) with the authenticated producer’s owner ID. Composite foreign keys prevent cross-owner references. The users table stores a session version for bulk revocation and a single expiring reset digest. Preferences use the owner ID as the primary key.

```mermaid
erDiagram
    users ||--o{ api_tokens : issues
    users ||--o{ request_keys : retries
    users ||--o| user_preferences : configures
    users ||--o{ documents : owns
    documents ||--o{ document_versions : contains
    document_versions ||--o{ chunks : locates
    document_versions ||--o{ ingestion_jobs : processes
    users ||--o{ conversations : saves
    conversations ||--o{ conversation_documents : selects
    documents o|--o{ conversation_documents : scopes
    conversations ||--o{ messages : contains
    messages ||--o{ citations : cites
    chunks o|--o{ citations : supports
    messages ||--o{ retrieval_runs : traces
    messages ||--o{ message_feedback : receives
    users ||--o{ evaluation_datasets : owns
    evaluation_datasets ||--o{ evaluation_cases : defines
    evaluation_datasets ||--o{ evaluation_runs : benchmarks
    evaluation_runs ||--o{ evaluation_results : produces
    evaluation_cases ||--o{ evaluation_results : grades
```

## Selected fields beyond IDs and timestamps

| Table | Fields and constraints |
| --- | --- |
| users | normalized email unique, password hash, session version, expiring reset digest |
| request_keys | owner, operation, key, request fingerprint and serialized result |
| api_tokens | token hash unique, label, scopes, expires_at, revoked_at |
| user_preferences | owner unique, theme, inference preference |
| documents | title, active_version_id nullable, deletion state |
| document_versions | document_id, revision, SHA-256, filename, storage key, format, extracted text, status. Unique revision per document |
| chunks | version_id, ordinal, text, section, page, offsets, embedding vector(384), lexical search vector. Unique ordinal per version |
| ingestion_jobs | version_id, stage, attempt, progress, sanitized failure code |
| conversations | title, scope mode, last activity |
| conversation_documents | conversation_id, nullable document_id, unavailable flag |
| messages | conversation_id, role, text, status, optional parent_message_id for regeneration |
| citations | message_id, reference number, nullable chunk_id, source range, availability. Unique number per message |
| retrieval_runs | message_id, rewritten query, ranked chunk IDs, scores, timings, model, token counts, expires_at |
| message_feedback | message_id, vote, unique owner and message |
| evaluation_datasets | name, dataset revision |
| evaluation_cases | dataset_id, category, split, question, expected answer, evidence coordinates, expected refusal |
| evaluation_runs | dataset_id, configuration snapshot, model revisions, status |
| evaluation_results | run_id, case_id, scores, latency, failure reason. Unique case per run |

## Integrity and lifecycle

- Pair owner IDs with parent IDs in foreign keys. Apply row-level security in addition to request checks. Ensure pooled connections cannot carry a previous request’s owner into the next transaction.
- Constrain the active version to the same document. Serialize replacement creation and allow one pending replacement. Check deletion state again when publishing. Keep historical chunk coordinates immutable.
- Index owner and hash for deduplication, owner and activity for chat pagination, and version and ordinal for previews. Benchmark vector retrieval against the exact baseline before selecting an approximate index.
- Preserve explicit selection mode even when every selected document disappears. Mark affected selections and citations unavailable before removing references. Remove derived diagnostics tied to deleted content.
- Keep browser sessions in Redis. Temporary chats bypass persistent conversations, messages, feedback and diagnostics. See [retention](SPEC.md#retention-defaults).
