FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.10.7 /uv /bin/uv
WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
ENV PATH="/srv/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1
COPY scripts/models.py scripts/
# The downloader creates private temporary files. Make just the verified public
# weights and tokenizers readable by the non-root API and worker.
RUN python scripts/models.py \
    && chmod 0444 /srv/data/models/*.json /srv/data/models/*.onnx \
    && mkdir -p /srv/data/files /srv/data/logs /srv/data/backups /srv/data/results \
    && chown 10001 /srv/data/files /srv/data/logs /srv/data/backups /srv/data/results
COPY apps/__init__.py apps/
COPY apps/api apps/api
COPY packages packages
COPY workers workers
COPY alembic.ini ./
COPY migrations migrations
COPY evaluations evaluations
COPY scripts scripts
USER 10001
RUN python -c "from scripts.models import FILES, verify, Path; assert all(verify(Path('data/models') / name, digest) for name, (_, digest) in FILES.items())"
CMD ["uvicorn", "apps.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
