"""Private library, chat and evaluation storage."""

from alembic import op

revision = "0002"
down_revision = "0001"

# Each parent key includes the owner, so a valid foreign UUID alone never grants a reference.
tables = {
    "documents": """title text NOT NULL, active_version_id uuid, deleted_at timestamptz""",
    "document_versions": """document_id uuid NOT NULL, revision int NOT NULL CHECK(revision>0),
 sha256 text NOT NULL, filename text NOT NULL, storage_key text NOT NULL, format text NOT NULL,
 extracted_text text, status text NOT NULL,
 UNIQUE(owner_id,document_id,revision), UNIQUE(owner_id,document_id,id),
 FOREIGN KEY(owner_id,document_id) REFERENCES documents(owner_id,id) ON DELETE CASCADE""",
    "chunks": """version_id uuid NOT NULL, ordinal int NOT NULL, content text NOT NULL, section text,
 page int, start_offset int NOT NULL, end_offset int NOT NULL CHECK(end_offset>=start_offset),
 search_vector tsvector GENERATED ALWAYS AS (to_tsvector('english',content)) STORED,
 UNIQUE(owner_id,version_id,ordinal),
 FOREIGN KEY(owner_id,version_id) REFERENCES document_versions(owner_id,id) ON DELETE CASCADE""",
    "ingestion_jobs": """version_id uuid NOT NULL, stage text NOT NULL, attempt int NOT NULL DEFAULT 1,
 progress int NOT NULL DEFAULT 0 CHECK(progress BETWEEN 0 AND 100), failure_code text,
 FOREIGN KEY(owner_id,version_id) REFERENCES document_versions(owner_id,id) ON DELETE CASCADE""",
    "conversations": """title text NOT NULL, scope_mode text NOT NULL CHECK(scope_mode IN ('library','selected')),
 last_activity timestamptz NOT NULL DEFAULT now()""",
    "conversation_documents": """conversation_id uuid NOT NULL, document_id uuid,
 unavailable boolean GENERATED ALWAYS AS (document_id IS NULL) STORED,
 UNIQUE(owner_id,conversation_id,document_id),
 FOREIGN KEY(owner_id,conversation_id) REFERENCES conversations(owner_id,id) ON DELETE CASCADE,
 FOREIGN KEY(owner_id,document_id) REFERENCES documents(owner_id,id) ON DELETE SET NULL (document_id)""",
    "messages": """conversation_id uuid NOT NULL, role text NOT NULL, content text NOT NULL, status text NOT NULL,
 parent_message_id uuid, UNIQUE(owner_id,conversation_id,id),
 FOREIGN KEY(owner_id,conversation_id) REFERENCES conversations(owner_id,id) ON DELETE CASCADE,
 FOREIGN KEY(owner_id,conversation_id,parent_message_id) REFERENCES messages(owner_id,conversation_id,id)""",
    "citations": """message_id uuid NOT NULL, reference_number int NOT NULL, chunk_id uuid,
 start_offset int, end_offset int, available boolean GENERATED ALWAYS AS (chunk_id IS NOT NULL) STORED,
 UNIQUE(owner_id,message_id,reference_number),
 FOREIGN KEY(owner_id,message_id) REFERENCES messages(owner_id,id) ON DELETE CASCADE,
 FOREIGN KEY(owner_id,chunk_id) REFERENCES chunks(owner_id,id) ON DELETE SET NULL (chunk_id)""",
    "retrieval_runs": """message_id uuid NOT NULL, rewritten_query text, diagnostics jsonb,
 expires_at timestamptz NOT NULL DEFAULT now()+interval '7 days',
 FOREIGN KEY(owner_id,message_id) REFERENCES messages(owner_id,id) ON DELETE CASCADE""",
    "message_feedback": """message_id uuid NOT NULL, vote smallint NOT NULL CHECK(vote IN (-1,1)),
 UNIQUE(owner_id,message_id),
 FOREIGN KEY(owner_id,message_id) REFERENCES messages(owner_id,id) ON DELETE CASCADE""",
    "evaluation_datasets": "name text NOT NULL, revision int NOT NULL, UNIQUE(owner_id,name,revision)",
    "evaluation_cases": """dataset_id uuid NOT NULL, category text NOT NULL, split text NOT NULL,
 question text NOT NULL, expected_answer text, evidence jsonb, expected_refusal boolean NOT NULL,
 UNIQUE(owner_id,dataset_id,id),
 FOREIGN KEY(owner_id,dataset_id) REFERENCES evaluation_datasets(owner_id,id) ON DELETE CASCADE""",
    "evaluation_runs": """dataset_id uuid NOT NULL, configuration jsonb NOT NULL, status text NOT NULL,
 UNIQUE(owner_id,dataset_id,id),
 FOREIGN KEY(owner_id,dataset_id) REFERENCES evaluation_datasets(owner_id,id) ON DELETE CASCADE""",
    "evaluation_results": """dataset_id uuid NOT NULL, run_id uuid NOT NULL, case_id uuid NOT NULL,
 scores jsonb, latency_ms int, failure_reason text, UNIQUE(owner_id,run_id,case_id),
 FOREIGN KEY(owner_id,dataset_id,run_id) REFERENCES evaluation_runs(owner_id,dataset_id,id) ON DELETE CASCADE,
 FOREIGN KEY(owner_id,dataset_id,case_id) REFERENCES evaluation_cases(owner_id,dataset_id,id) ON DELETE CASCADE""",
}


def upgrade() -> None:
    for name, fields in tables.items():
        op.execute(f"""CREATE TABLE {name} (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(), owner_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
          created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(owner_id,id), {fields})""")
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY own ON {name} TO doclens_app USING
          (owner_id=nullif(current_setting('doclens.owner',true),'')::uuid)""")
        op.execute(f"GRANT SELECT,INSERT,UPDATE,DELETE ON {name} TO doclens_app")
    op.execute("""ALTER TABLE documents ADD CONSTRAINT active_revision
        FOREIGN KEY(owner_id,id,active_version_id) REFERENCES document_versions(owner_id,document_id,id)
        DEFERRABLE INITIALLY DEFERRED""")
    op.execute("CREATE INDEX version_hash ON document_versions(owner_id,sha256)")
    op.execute("""CREATE UNIQUE INDEX one_pending ON document_versions(owner_id,document_id)
        WHERE status NOT IN ('ready','failed','cancelled')""")
    op.execute("CREATE INDEX conversation_activity ON conversations(owner_id,last_activity DESC)")


def downgrade() -> None:
    op.execute("ALTER TABLE documents DROP CONSTRAINT active_revision")
    for name in reversed(tables):
        op.execute(f"DROP TABLE {name}")
