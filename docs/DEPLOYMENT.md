# Installation and operations

DocLens is designed for a single trusted workstation. Choose one setup per host. All commands start at the repository root. Never expose Redis, Mailpit or the unauthenticated monitoring pages to a public network.

## Compose

Install Docker Engine with Compose v2 and Python 3.13. A GPU is optional. Allow network access during the initial build for the pinned packages, images and models. The app does not need a paid service. On a fresh checkout run the following commands.

```sh
python scripts/bootstrap.py
docker compose --profile '*' config --quiet
docker compose up --build --wait --wait-timeout 240
docker compose exec -T api python scripts/demo_accounts.py
docker compose exec -T api python -m scripts.profile_check standard
```

The bootstrap script creates two distinct random database passwords and preserves an existing `.env`. Keep it private. The database initializes pgvector. The migration container applies Alembic revisions as the bootstrap owner and exits. The API and worker use the restricted role. Preflight checks verify that the runtime user can read the four downloaded model files.

Open [DocLens](http://127.0.0.1:3000) and [service status](http://127.0.0.1:3000/status). Stop with `docker compose --profile '*' down`. Keep volumes between starts. The CI job alone removes its disposable volumes.

## Native workstation

Use uv 0.10.7, Python 3.13, Node.js 24 and pnpm 11.25.0. Provide PostgreSQL 17 with a matching pgvector extension, Redis, Mailpit and Ollama on PATH. The native runner can also find one portable Windows executable per tool under the ignored `.tools/` directory. On Windows this build was tested with PostgreSQL 17.12 and a [community pgvector build for Windows](https://github.com/andreiramani/pgvector_pgsql_windows/releases/tag/1.0.0). For containers use the bundled pgvector image.

```sh
uv sync --locked
pnpm install --frozen-lockfile
pnpm build
uv run python -m scripts.local --pull
```

The supervisor uses `data/native/postgres` for its own database. It checks for busy ports before starting services. It downloads and verifies the ONNX weights and tokenizers in `data/models`, runs migrations, starts a single worker, then starts the API, maintenance process and standalone web server. Run PostgreSQL as an ordinary OS user. Do not reuse volumes from the Compose setup. The credential file must match the existing cluster.

Use `--cpu` for CPU-only discovery on an Ollama instance the supervisor starts. Use `--no-web` with `pnpm dev` in another terminal for frontend development. Stop with Ctrl+C or `uv run python -m scripts.local --stop`. Keep the supervisor terminal open during use.

## Model connectivity

For host inference use [Ollama local-only mode](https://docs.ollama.com/faq) with `OLLAMA_NO_CLOUD=1`. Pull [Qwen 2.5 3B](https://ollama.com/library/qwen2.5:3b) using `ollama pull qwen2.5:3b`. A new model server launched by DocLens uses loopback, `data/ollama`, one loaded model, one parallel request and `LLAMA_ARG_CACHE_RAM=0` to disable the extra host prompt cache. Idle weights unload after two minutes by default. Export `OLLAMA_KEEP_ALIVE` in the launching shell to override the interval. An already running server keeps its own configuration. The generator is optional for indexing and search.

The native API uses `OLLAMA_URL` on port 11434. Compose uses `HOST_OLLAMA_URL` at the Docker host gateway. Test [the API probe](http://127.0.0.1:8000/health/ollama) from the running application. A successful probe checks the server. Also confirm the required model in `ollama list`. A host server listening only on loopback can be unreachable from a Linux container. Use the native application with Compose dependencies as described in the [README](../README.md#native-development), or bind Ollama only to a private address reachable from the container and restrict access at the host firewall.

Keep `CLOUD_ENDPOINT`, `CLOUD_MODEL` and `CLOUD_KEY` empty for local use. A configured external provider could charge for requests. No such provider is needed by the app, tests, evaluation or CI.

## Services and profiles

| Service | Local port or command |
| --- | --- |
| Next.js workspace | 3000 |
| FastAPI and OpenAPI | 8000, [API explorer](http://127.0.0.1:8000/docs) |
| PostgreSQL and Redis | 5432 and 6379 |
| Mailpit | SMTP 1025, [inbox](http://127.0.0.1:8025) |
| Ollama | 11434 on the host |
| Optional monitoring | [Prometheus](http://127.0.0.1:9090) and [Grafana](http://127.0.0.1:3001/d/doclens-health) |

Set `PROFILE` in `.env` before starting. Compose's `--profile` switch independently selects optional services.

| Runtime profile | Application setting and optional services |
| --- | --- |
| standard | Default V4, CPU embedding and reranking, local generation |
| lite | Defaults to V2 or lower, at most two CPU inference threads and one answer at a time. Explicit evaluation variants remain available |
| development | Full pipeline. Start `docker compose --profile development up --build --wait` to include Prometheus and Grafana |
| evaluation | Reuse the isolated benchmark runner. After starting the core services, run `docker compose --profile evaluation run --rm --no-deps benchmark` to measure retrieval into the measurements volume |

Check a running instance with `uv run python -m scripts.profile_check lite`, substituting the selected profile. The probe assumes the default pipeline setting and open local registration. It creates two synthetic users, checks private search and deletes both. The [example configuration](../.env.example) documents limits. Never paste expanded Compose output into issue reports because it includes passwords.

## Monitoring and maintenance

Use `docker compose --profile monitoring up --wait` to add only the monitoring tools. The provisioned dashboard uses a read-only anonymous viewer on loopback. Verify `up{job="doclens"}` in Prometheus. The bundled scrape expects the default development metrics endpoint. If using `METRICS_TOKEN`, configure the scraper to pass a bearer token from a private secret file. In production the API hides unprotected metrics. This stack does not provide a public HTTPS gateway.

Both launchers run `python -m scripts.maintenance --watch` every 15 minutes under the operator credentials. Use `uv run python -m scripts.maintenance` for one pass. Defaults are seven days for private retrieval diagnostics, 14 for request logs, 30 for terminal ingestion jobs and snapshots, and one day for replay keys. The sweep fails stalled work and retries file deletion. See [recovery](RECOVERY.md) and [troubleshooting](TROUBLESHOOTING.md).

## Repository layout

| Directory | Purpose |
| --- | --- |
| `apps/api`, `apps/web` | Authenticated API and client |
| `workers`, `packages/rag` | Asynchronous ingestion and shared model stages |
| `migrations`, `infrastructure` | Data schema, container builds and monitoring |
| `evaluations` | Frozen synthetic corpus, runners and measurements |
| `scripts`, `tests` | Operational commands and regression tests |
| `docs`, `.github/workflows` | Evidence, design and CI |
