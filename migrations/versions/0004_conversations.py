"""Chat progress that survives browser reconnects."""

from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.execute("""ALTER TABLE messages ADD COLUMN stages text[] NOT NULL DEFAULT '{}',
      ADD COLUMN failure_code text, ALTER COLUMN created_at SET DEFAULT clock_timestamp()""")
    op.execute("CREATE INDEX message_history ON messages(owner_id,conversation_id,created_at)")
    op.execute(
        "CREATE UNIQUE INDEX pending_reply ON messages(conversation_id) WHERE status='pending'"
    )
    op.execute("CREATE INDEX runs_by_message ON retrieval_runs(owner_id,message_id)")


def downgrade() -> None:
    op.execute("DROP INDEX runs_by_message,pending_reply,message_history")
    op.execute(
        "ALTER TABLE messages DROP stages,DROP failure_code,ALTER COLUMN created_at SET DEFAULT now()"
    )
