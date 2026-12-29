# DocLens

Ask questions about PDFs, Word documents, Markdown and text files on your computer. Select a citation to see the exact sentence in the version you searched, even after you replace the file.

[Try the evidence challenge](#can-you-trust-the-answer) · [Run locally](#local-setup) · [Architecture](docs/ARCHITECTURE.md) · [Benchmarks](docs/RESULTS.md) · [Changelog](CHANGELOG.md)

![DocLens answers a question about the Ridge Trail and highlights the quoted distance in the Alpine field guide](docs/screenshots/citation.png)

## Can you trust the answer?

**Try it here.** You asked for five help desk extensions. DocLens returned equipment 331, transport 333, expenses 334 and access 332. Every number has a matching citation. Would you send this list?

<details>
<summary>Check the original evidence</summary>

**One number is missing.** The source also lists entry at **330**. This happened in [held-out case 04](docs/REVIEW.md#beacon-hill). Checking that each quote is accurate catches invented numbers. Checking that every requested desk is present catches omissions.

</details>

**[Open the three-question demo](docs/demo.html)**, select **Download raw file** on GitHub and open the saved HTML file in a browser. It uses fixed examples, runs offline and needs no model. For a live model, follow the [guided walkthrough](docs/DEMO.md) to inspect citations, replace a source and test a refusal.

| Choose which files to search | Inspect retrieval and latency |
| --- | --- |
| [![Library showing two indexed documents ready to search](docs/screenshots/library.png)](docs/screenshots/library.png) | [![Evaluation dashboard comparing four pipelines on the development split](docs/screenshots/dashboard.png)](docs/screenshots/dashboard.png) |

## How the answer reaches the page

1. **Index in the background.** A Celery worker processes the upload. Wait for **Ready** in Library before asking about it.
2. **Find evidence.** Keyword search helps with exact names and numbers. Vector search finds related wording. DocLens combines their rankings, then a cross-encoder scores the strongest candidates against the question.
3. **Check the quotation.** The model selects sentence numbers. The server reconstructs the text and offsets from the source version. The model can decline when the passages do not support an answer.

### What changed in the benchmark?

On the same [30 held-out questions](docs/RESULTS.md#four-pipeline-comparison), adding keyword search raised Recall@5 from **77.2% to 82.0%**. Reranking raised it to **91.2%** and increased median retrieval time from **14 to 128 ms**. Rewriting follow-ups brought recall to **99.2%**. Recall measures how much of the expected evidence appeared in the top five results.

The default pipeline returned answers for **23 of 25** supported questions. **22** contained all labeled evidence. It declined the other two supported questions and all five unsupported questions. Five negative examples leave considerable uncertainty about refusal behavior on new documents.

[Inspect the raw report](evaluations/reports/heldout-v4.json) · [Review all 30 cases](docs/REVIEW.md) · [Reproduce the evaluation](docs/EVALUATION.md)

## Local setup

Clone the repository with `git clone https://github.com/Saurav220/DocLens.git` and run `cd DocLens`.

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
| How was DocLens built? | [Follow a question through the code](docs/LEARNING_GUIDE.md) |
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
