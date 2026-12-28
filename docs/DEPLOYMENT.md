# DocLens deployment and repository plan

Round 11 defines the intended layout and operating model. The first release targets local use. A hosted demonstration is optional after that release.

## Monorepo

| Path | Responsibility |
| --- | --- |
| `apps/api/` | FastAPI application |
| `apps/web/` | Next.js workspace |
| `packages/rag/` | Shared Python pipeline stages |
| `workers/` | Background job entry points |
| `evaluations/` | Benchmark datasets and runners |
| `infrastructure/` | Service and monitoring configuration |
| `scripts/` | Setup, backup, restore and verification |
| `docs/` | Specification, design decisions and guides |
| `.github/workflows/` | Automated checks and release workflows |
| `compose.yaml` | Local services and profiles |
| `.env.example` | Documented configuration defaults without secrets |
| `README.md` | Project overview and setup entry point |

Manage Python dependencies with uv and frontend dependencies with pnpm. Pin versions and commit lockfiles.

## Local runtime

Follow the [setup instructions](../README.md#local-setup). Phase 1 binds services to loopback. PostgreSQL uses 5432, Redis 6379, Mailpit SMTP 1025 and its web UI 8025, FastAPI 8000 and Next.js 3000. The database initializes pgvector on first volume creation. Compose uses service DNS for container traffic. Keep these development credentials and ports local.

The native API probes `OLLAMA_URL` on localhost. Containers use `HOST_OLLAMA_URL` through the Docker host gateway. Both probe `/api/version` without downloading a model. If only the native probe works, check host listener reachability from Docker. Model availability does not gate startup.

Use `docker compose ps` and `docker compose logs api worker` to diagnose startup failures. For a port conflict, stop the conflicting local development instance or change the host mapping and corresponding native client settings. Avoid running both the container and native app on the same ports.

Use Docker Compose for PostgreSQL, Redis, Mailpit and application services. Run Ollama directly on the Windows host. Phase 1 uses a single Compose stack with optional native development. The following profiles are planned as pipeline and evaluation services become available.

| Profile | Purpose |
| --- | --- |
| Lite | Limit resource use on constrained machines |
| Standard | Run the complete RAG pipeline |
| Development | Enable development and debugging tools |
| Evaluation | Run reproducible benchmarks |

Keep resource-intensive services optional. Validate environment variables with Pydantic Settings, document defaults and separate configurations by environment. Keep credentials out of version control.

## Operations

Provide structured JSON logs, request tracing, health checks and Prometheus-compatible metrics. Offer Grafana as an optional dashboard. Apply the [privacy and retention rules](SPEC.md#access-and-privacy) to operational data.

Provide scripts to back up PostgreSQL, original documents and required application configuration. Expire backups after 30 days. Keep deletion records available independently of the snapshot being restored for as long as a backup could contain the deleted data.

Restore in isolation. Apply all subsequent permanent deletions to database records, files and derived indexes. Verify that deleted accounts and documents remain inaccessible before enabling traffic or restarting workers.

## Release and portfolio

Use semantic versioning, Conventional Commits, changelogs and automated release checks. Follow the [evaluation and testing plan](EVALUATION.md).

Publish an installation guide, troubleshooting guide, API documentation, architecture diagrams, database entity-relationship diagrams and RAG sequence diagrams. Include measured benchmark reports, screenshots, a demo walkthrough and an explanation of engineering trade-offs.
