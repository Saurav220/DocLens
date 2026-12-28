# DocLens

*Ask your documents. Verify every answer.*

DocLens is a local-first document assistant. Upload PDF, DOCX, Markdown or text files, select a collection of sources and ask a question. Each quoted sentence links back to its location in the original version. When the evidence is insufficient, the assistant can decline to answer.

**1.0.0** includes private libraries, background indexing, hybrid retrieval, reranking, local generation, saved or temporary chats, feedback, export and a benchmark dashboard. No paid API, cloud account or GPU is required. The default setup uses your own computer.

![DocLens showing a cited answer and its highlighted original passage](docs/screenshots/citation.png)

In the [30-case held-out review](docs/REVIEW.md), the default pipeline answered 23 of 25 answerable questions and declined all five unsupported questions. One list was incomplete. See [measurements and limitations](docs/RESULTS.md), the [walkthrough](docs/DEMO.md) and [changelog](CHANGELOG.md).

## Local setup

Use Docker Engine with Compose v2 or newer and Python 3.13 (or uv). Run from the repository root. The first command creates a private local password and preserves an existing `.env`. With uv, use `uv run --no-project --python 3.13 scripts/bootstrap.py` instead of the first command.

```sh
python scripts/bootstrap.py
docker compose up --build --wait
```

Open the [workspace](http://localhost:3000), [status](http://localhost:3000/status), [API docs](http://localhost:8000/docs) or [Mailpit](http://localhost:8025). Stop with `docker compose down`. The PostgreSQL volume persists. Keep both passwords in `.env`. A one-shot migration service prepares the database before the API and worker start.

For answers, start [Ollama](https://ollama.com/) on the host with `OLLAMA_NO_CLOUD=1` and run `ollama pull qwen2.5:3b`. Check [model connectivity](http://localhost:8000/health/ollama). The first build downloads checksum-verified retrieval models. Search and library management work without a generator. Leave the cloud settings empty for local use. If the container cannot reach a loopback-only host, see the [setup alternatives](docs/DEPLOYMENT.md#model-connectivity).

Create an account, choose the sample guide and ask **How long is the Ridge Trail?** Select citation 1 to check the distance in context.

See the [account API walkthrough](docs/API.md#account-walkthrough) for cookies, CSRF and token permissions.

| Probe | Expected behavior |
| --- | --- |
| [Liveness](http://localhost:8000/health/live) | HTTP 200 when the API responds |
| [Readiness](http://localhost:8000/health/ready) | HTTP 200 when PostgreSQL and Redis respond, otherwise 503 with individual statuses |
| [Ollama](http://localhost:8000/health/ollama) | Reports optional host connectivity. No model download or GPU required |

## Native development

Use uv 0.10.7, Python 3.13, Node.js 24 and pnpm 11.25.0. With PostgreSQL 17 plus pgvector, Redis, Mailpit and Ollama executables available, the [native launcher](docs/DEPLOYMENT.md#native-workstation) starts the whole stack on loopback.

```sh
uv sync --locked
pnpm install --frozen-lockfile
pnpm build
uv run python -m scripts.local --pull
```

Stop the supervisor with Ctrl+C or `uv run python -m scripts.local --stop`. Add `--cpu` when starting a dedicated model server without GPU discovery. To use Docker for the dependencies and run the application in development mode, use the following commands instead.

```sh
uv sync --locked
uv run python scripts/bootstrap.py
uv run python scripts/models.py
pnpm install --frozen-lockfile
docker compose up -d --wait db redis mailpit
uv run alembic upgrade head
```

Run each command below in a separate terminal from the root. The worker needs Redis.

```sh
uv run uvicorn apps.api.main:app --reload --no-access-log
pnpm dev
uv run celery -A workers.app:app worker --pool=solo --loglevel=WARNING
uv run python -m scripts.maintenance --watch
```

The API reads `.env`. The native web server defaults to `http://127.0.0.1:8000`. Export `API_URL` in its shell for a different address. See [deployment notes](docs/DEPLOYMENT.md) for ports and host model connectivity.

## Run the checks

The Python suite starts disposable PostgreSQL and Redis instances using Testcontainers. With local PostgreSQL 17 and Redis executables instead of Docker, replace the pytest line with `uv run python scripts/test_native.py -q`. See [test setup](docs/TESTING.md#phase-2-integration-tests).

```sh
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run python -m scripts.openapi --check
uv run python -m scripts.release --candidate
uv run python -m pytest
pnpm lint
pnpm typecheck
pnpm test
pnpm build
docker compose config --quiet
```

The [CI workflow](.github/workflows/ci.yml) also starts the stack and checks pgvector, worker connectivity, the web page, API and Mailpit on a Linux runner.

## Start here

| Question | Guide |
| --- | --- |
| What should users be able to do? | [Product requirements](docs/PRD.md) · [Glossary](GLOSSARY.md) |
| Which decisions were accepted? | [Specification](docs/SPEC.md) |
| How does a question become a cited answer? | [Architecture](docs/ARCHITECTURE.md) · [Schema](docs/DATABASE.md) · [API](docs/API.md) |
| How is private data handled? | [Security](SECURITY.md) |
| What ships first? | [Roadmap](docs/ROADMAP.md) · [Engineering checklist](docs/TASKS.md) |
| How will quality be measured? | [Testing](docs/TESTING.md) · [Evaluation](docs/EVALUATION.md) |
| How will it run? | [Deployment](docs/DEPLOYMENT.md) |
| What should I do if something fails? | [Troubleshooting](docs/TROUBLESHOOTING.md) · [Backup and recovery](docs/RECOVERY.md) |
| What are the measured trade-offs? | [Results](docs/RESULTS.md) · [Held-out review](docs/REVIEW.md) |

The [118 decisions](docs/SPEC.md) describe the target product. The [OpenAPI contract](docs/openapi.json) describes the implemented API. Local v1.0 requires all ten phases and passing release checks.
