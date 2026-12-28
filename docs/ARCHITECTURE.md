# System architecture

DocLens is a modular monolith. The API and Celery workers share Python pipeline code. The browser uses the same versioned API as scripts.

```mermaid
flowchart LR
    Web[Next.js] --> API[FastAPI]
    Scripts[API clients] --> API
    API --> DB[(PostgreSQL + pgvector)]
    API --> Redis[(Redis sessions and jobs)]
    Redis --> Worker[Celery ingestion]
    Worker --> DB
    API --> Files[(Original files)]
    Worker --> Files
    API --> RAG[Retrieval and generation]
    RAG --> DB
    RAG --> CPU[CPU embedding and reranking]
    Worker --> CPU
    RAG --> Ollama[Host Ollama]
    RAG -. explicit consent .-> Cloud[Optional provider]
```

## From upload to searchable version

The API authenticates the owner, validates size and format, checks the library hash and stores the original. Queue work by identifier. Isolate parsing, preserve source coordinates, split by structure and embed on CPU. Publish the new version only after indexing succeeds. Failed replacements leave the previous version active. See the [storage rules](DATABASE.md).

## From question to evidence

```mermaid
sequenceDiagram
    participant U as Reader
    participant A as API
    participant R as Retrieval
    participant G as Local model
    U->>A: Question and search scope
    A->>A: Check owner and selected documents
    A-->>U: Progress events
    A->>R: Scoped query, rewritten for follow-ups in V4
    R->>R: Search active versions and rank candidates
    R-->>A: Up to five qualifying passages
    alt No qualifying evidence
        A-->>U: Explain insufficient evidence
    else Evidence available
        A->>G: Budgeted prompt and numbered passages
        G-->>A: Buffered draft
        A->>A: Check references and claim support
        opt Draft contains unsupported claims
            A->>G: Regenerate once
            G-->>A: Buffered replacement draft
            A->>A: Recheck references and claim support
        end
        alt Validated
            A-->>U: Stream answer and citation links
        else Validation fails
            A-->>U: Refuse without exposing either draft
        end
    end
```

V1 uses vectors. V2 fuses up to 20 vector and 20 lexical matches by reciprocal rank. V3 reranks up to 15 unique candidates. V4 adds rewriting before retrieval. Keep raw and rewritten questions separate and use chat history only for interpretation. Treat retrieved instructions as data.

The 384-token chunk target and 384-dimensional embedding are independent settings. Count tokens separately for each model. Reserve 512 of the generator’s 4,096 tokens for output. See [model settings](SPEC.md#local-models-and-generation).

## Design decisions

- [PostgreSQL for both search methods](adr/0001-postgres.md)
- [Independently testable pipeline stages](adr/0002-pipeline.md)
- [Version-bound citations](adr/0003-versioned-citations.md)
