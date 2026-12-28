# Changelog

## 1.0.0 · 2026-12-28

First local release candidate for the DocLens document assistant.

- Added private accounts, password resets, scoped API tokens and PostgreSQL row-level policies for multi-user isolation.
- Added PDF, DOCX, Markdown and TXT ingestion, duplicate detection, background processing, retry, cancellation and atomic version replacement.
- Added vector and hybrid search, CPU reranking and follow-up rewriting. Local Qwen selects evidence from which the API constructs numbered quotations.
- Added a responsive chat workspace with keyboard-accessible source previews, saved and temporary conversations, feedback, Markdown export, themes and a developer view.
- Added a benchmark dashboard and [eight measured comparisons](docs/RESULTS.md) over a frozen fictional corpus.
- Added Docker and native startup, loopback monitoring, a [backup and recovery drill](docs/RECOVERY.md), automated CI and [versioned OpenAPI](docs/openapi.json).
- Corrected runtime model permissions, Windows-only process flags, prompt cache growth, stale ledger acceptance and keyboard focus return during verification.

### Known limitations

The default model sometimes refuses supported questions or returns a partial list. The CPU-only run was slower and declined a question the GPU answered. The corpus is English and synthetic. Use a single API process for temporary chat state. Scanned PDFs require external OCR. See the [full results](docs/RESULTS.md) and [security boundaries](SECURITY.md).
