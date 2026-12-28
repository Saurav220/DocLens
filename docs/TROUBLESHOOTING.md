# Troubleshooting

Check [service status](http://127.0.0.1:3000/status), [readiness](http://127.0.0.1:8000/health/ready) and [local model connectivity](http://127.0.0.1:8000/health/ollama) in that order. Record the request ID from a failed response. Keep private questions, documents, cookies and configuration values out of issue reports.

| Symptom | What to check |
| --- | --- |
| Bootstrap variables missing | Run `python scripts/bootstrap.py` from the repository root. If the database already exists, recover the original matching `.env`. Recreating passwords does not rotate an existing cluster. |
| Port busy | Run one application stack at a time. Close the native supervisor with `uv run python -m scripts.local --stop` or stop the matching Compose project with `docker compose --profile '*' down`. Do not delete volumes to free a port. |
| Migration service exited | A zero exit code is expected. For a failure inspect `docker compose ps --all` and `docker compose logs migrate` locally. Check PostgreSQL 17, pgvector and role credentials. |
| Missing `vector` extension | Use the Compose image or install the extension built for the exact PostgreSQL major version and architecture. Restart the database and rerun migration. |
| Model checksum or download failed | Check free space, HTTPS access to Hugging Face and proxy configuration. Retry `uv run python scripts/models.py`. Never bypass checksum verification. |
| Indexing stalls | Check `docker compose exec -T worker celery -A workers.app:app inspect ping` or the native worker log. The worker and API must share the originals volume. Rebuild the image if model weights are unreadable by UID 10001. After a failed job, use Retry. |
| No extractable text | Image-only PDFs need OCR outside this release. Use a text-based PDF, DOCX, UTF-8 Markdown or TXT file. Check file and page limits. |
| Search works but answers fail | Check `ollama list` and [host connectivity](DEPLOYMENT.md#model-connectivity). Confirm the runtime uses the model store containing `qwen2.5:3b`. The app never switches to a provider automatically. |
| Memory pressure or model timeout | On a dedicated Ollama server use one loaded model and one parallel request. Disable its additional prompt cache as described in [deployment](DEPLOYMENT.md). Try `--cpu` or `PROFILE=lite`. First model load is slower than warm requests. |
| Wrong or incomplete answer | Verify the source selection and active version. Inspect passage scores and retry with the exact document name or a narrower question. Check each citation before relying on the answer. |
| Missing citation after deletion | Saved text remains, but a deleted source is unavailable. Re-select documents to continue. Old versions of a replaced source remain readable until the document is deleted. |
| Login or CSRF failure | Use the same host name throughout. Sign in again after session expiry. Production cookies require HTTPS. Obtain a fresh CSRF token after a session change. |
| Missing reset email | Open [Mailpit](http://127.0.0.1:8025) locally. Confirm that the API can reach SMTP and use the latest reset code. Local Mailpit does not deliver real mail. |
| Empty monitoring chart | Check `up{job="doclens"}` after a scrape interval and generate some API requests. If metrics require a bearer token, provision the same token privately for the scraper. |
| Recovery refuses a snapshot | Preserve both the snapshot and current ledger. Follow the [offline recovery procedure](RECOVERY.md). Never discard pending records just to pass verification. |

Native service output is under `data/native`. Request metadata is under `data/logs`. Review and redact even operational logs before sharing. Neither the database nor the original files belong in a bug report.
