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
    API --> Metrics[Prometheus metrics]
    Metrics --> Grafana[Local dashboard]
    Operator[Maintenance process] --> DB
    Operator --> Files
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
        G-->>A: Selected sentence identifiers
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

V1 uses vectors. V2 fuses up to 20 vector and 20 lexical matches by reciprocal rank. V3 scores up to 15 unique candidates with a CPU cross-encoder and gives named entities priority for explicit comparisons. V4 resolves references to the subject of the previous question before retrieval. This rule-based rewrite can miss ambiguous references.

The model selects sentence numbers in a constrained JSON response. The server reconstructs every quote and offset from the selected version. A malformed selection gets one retry. A valid refusal returns immediately. This makes invented quotations much harder, while an exact quotation can still be irrelevant or incomplete. The benchmark measures those failures separately.

## Operating boundaries

Use a single API process. Temporary conversations and the local inference semaphore live in process memory. A restart clears temporary messages. Persistent jobs, saved chat stages and citations survive a restart. The maintenance process fails abandoned work and sweeps retention periods. A multi-process deployment would need coordinated volatile state and admission control.

The 384-token chunk target and 384-dimensional embedding are independent settings. Count tokens separately for each model. Reserve 512 of the generator’s 4,096 tokens for output. See [model settings](SPEC.md#local-models-and-generation).

## Design decisions

- [PostgreSQL for both search methods](adr/0001-postgres.md)
- [Independently testable pipeline stages](adr/0002-pipeline.md)
- [Version-bound citations](adr/0003-versioned-citations.md)
