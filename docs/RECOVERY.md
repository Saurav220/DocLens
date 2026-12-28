# Backup and recovery

Use the operator account on a trusted machine. Snapshots contain private documents, account email addresses and saved chat text. Store them on access-controlled, encrypted storage. The snapshot itself is a directory of plain files. Keep credentials, host configuration and the **current** deletion ledger in separate protected storage.

## Create and verify

For the native installation, run these commands with the local services running. Replace `SNAPSHOT` with the exact directory printed by the create command.

```sh
uv run python -m scripts.backups create
uv run python -m scripts.backups verify SNAPSHOT
```

The default parent is `data/backups`. In Compose use `docker compose exec -T maintenance python -m scripts.backups create` and the corresponding verify command. The named backups volume is mounted at `/srv/data/backups`. A second volume on the same disk does not protect against disk loss. Copy verified snapshots and the latest ledger to separately protected storage. Keep cloud synchronization off unless you have made a separate privacy decision.

The operator reads a repeatable PostgreSQL snapshot and copies every referenced original by owner and version ID. It verifies source hashes before publishing the directory. A manifest lists table and original checksums, schema revision, nonsecret pipeline settings and ledger identity. Passwords, tokens, reset codes, sessions, replay keys and retrieval diagnostics are excluded. A verification failure is a failed backup. Restart the operation if a concurrent deletion removed a required file.

## Restore offline

1. Quiesce writers, workers and maintenance. Keep only the database available. On a native installation, stop the supervisor and start `uv run python -m scripts.local --db-only` in its own terminal. This opens the existing cluster without provisioning a new database, migrating tables or launching application services. In Compose, stop web, API, worker and maintenance, then use a one-off maintenance container with `--no-deps`.
2. Use a **new** database name beginning with `doclens_restore_`, a nonexistent destination directory, the same Alembic revision and the latest independent deletion ledger. Never use a ledger copied only at snapshot time. Keep the original installation intact.
3. Restore with the operator command below. The example assumes the native storage layout and a target that has never been used.

```sh
uv run python -m scripts.backups restore SNAPSHOT --database doclens_restore_drill --storage data/recovery/drill --ledger data/files/_deletions
```

For a Compose drill, use a writable destination in the backups volume, separate from the snapshot. The test destination is for inspection only.

```sh
docker compose run --rm --no-deps maintenance python -m scripts.backups restore SNAPSHOT --database doclens_restore_drill --storage /srv/data/backups/drill-files --ledger /srv/data/files/_deletions
```

4. Check the restored owners, selected documents, conversation history, citation availability and remaining files. Confirm the restored user has no working old token, and that post-snapshot deletions are absent. If anything fails, keep the recovery database offline. Use a new target on a retry.
5. Configure the application to use the recovered database and associated file tree together. Start with an empty isolated Redis database, reset passwords using the recovery flow and verify owner isolation before admitting users. Reissue API tokens individually. Restored inference preferences default to local. Retry interrupted ingestion explicitly.

The restore applies all committed ledger events inside the database transaction before copying surviving originals. Unknown events, missing identities, incomplete ledgers, pending deletions, changed ledger contents and checksum failures block recovery. The tool checks known records against the live tree when available. If a disk loss destroys every newer copy of the ledger, an older internally consistent copy cannot prove that it is current. Do not reopen that recovery.

## Retention and drill

The maintenance process expires generated snapshots after 30 days. For a manual sweep use `uv run python -m scripts.backups expire`. Keep deletion records independently for as long as any copy might contain deleted data. Apply the same expiry policy to separately copied snapshots.

Run `uv run python scripts/test_native.py -q --no-cov tests/test_backup.py` on a native workstation or `uv run python -m pytest -q --no-cov tests/test_backup.py` with Docker. The drill uses a disposable cluster and a fresh recovery database. It checks the surviving vectors and original, post-snapshot account, document and conversation deletion, stale and uncertain ledger rejection, corruption detection, and retention before and after the 30-day cutoff.
