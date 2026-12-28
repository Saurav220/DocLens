"""Queryable embeddings and durable lifecycle state."""

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("ALTER TABLE chunks ADD COLUMN embedding vector(384)")
    op.execute(
        "ALTER TABLE document_versions ADD COLUMN bytes bigint NOT NULL DEFAULT 0, ADD COLUMN pages jsonb"
    )
    op.execute("""ALTER TABLE ingestion_jobs ADD COLUMN history jsonb NOT NULL DEFAULT '[]',
      ADD COLUMN updated_at timestamptz NOT NULL DEFAULT now()""")
    op.execute("""CREATE TABLE request_keys (
        owner_id uuid REFERENCES users ON DELETE CASCADE, operation text NOT NULL, key text NOT NULL,
        fingerprint text NOT NULL, result jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (owner_id,operation,key))""")
    op.execute("ALTER TABLE request_keys ENABLE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY own ON request_keys TO doclens_app USING
        (owner_id=nullif(current_setting('doclens.owner',true),'')::uuid)""")
    op.execute("GRANT SELECT,INSERT,UPDATE,DELETE ON request_keys TO doclens_app")
    op.execute(
        "CREATE INDEX jobs_by_version ON ingestion_jobs(owner_id,version_id,created_at DESC)"
    )
    op.execute("CREATE INDEX chunks_fts ON chunks USING gin(search_vector)")


def downgrade() -> None:
    op.execute("DROP INDEX chunks_fts, jobs_by_version")
    op.execute("DROP TABLE request_keys")
    op.execute("ALTER TABLE ingestion_jobs DROP history,DROP updated_at")
    op.execute("ALTER TABLE document_versions DROP bytes,DROP pages")
    op.execute("ALTER TABLE chunks DROP embedding")
