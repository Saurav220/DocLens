# Evaluation fixtures

[Revision 1](v1) contains 60 fictional source documents and 100 labeled questions across 10 fictional organizations. Three organizations are reserved for the held-out split. Every evidence label includes a filename, exact quotation and half-open character offsets. The [checksum](v1/SHA256) covers both normalized JSON payloads. Keep revision 1 immutable.

The same owner-scoped retrieval and generation paths run in a temporary PostgreSQL transaction. A fresh index is built once per invocation. The session closes without committing synthetic accounts, documents or vectors. Stored reports contain only fixture content. The web dashboard can run separate owner-private experiments on development cases. Held-out measurements are produced explicitly from the CLI.

## Reproduce a run

Prepare the [native workstation](../docs/DEPLOYMENT.md#native-workstation) with the local model server running. Start with retrieval alone. The commands below write to the ignored data directory to preserve the accepted reports.

```sh
uv run python scripts/test_native.py --benchmark --output data/retrieval
uv run python scripts/test_native.py --benchmark --generate --pipelines 4 1 2 3 --output data/experiments
```

After freezing changes and storing the development results, use the held-out split for a new assessment.

```sh
uv run python scripts/test_native.py --benchmark --split heldout --generate --pipelines 4 1 2 3 --output data/experiments
```

On an already migrated local database, replace `python scripts/test_native.py --benchmark` with `python -m evaluations.run`. The default output directory of the latter command is `evaluations/reports`, so specify `--output` to protect the packaged reports. Running with `--generate` requires the configured model in Ollama. There is no cloud benchmark path.

[Results](../docs/RESULTS.md) · [Method](../docs/EVALUATION.md) · [Held-out review](../docs/REVIEW.md) · [Raw reports](reports)
