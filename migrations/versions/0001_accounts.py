"""Private accounts and credentials. Run with the bootstrap database owner."""

import sqlalchemy as sa
from alembic import op
from psycopg import sql

from apps.api.settings import Settings

revision = "0001"
down_revision = None


def upgrade() -> None:
    db = op.get_bind()
    if not db.scalar(sa.text("SELECT 1 FROM pg_roles WHERE rolname='doclens_app'")):
        password = Settings().app_db_password.get_secret_value()
        # Format as a PostgreSQL literal. DDL does not accept bound parameters.
        with db.connection.driver_connection.cursor() as cursor:
            cursor.execute(
                sql.SQL("CREATE ROLE doclens_app LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD {}").format(
                    sql.Literal(password)
                )
            )
    op.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
    op.execute("""CREATE TABLE users (
        id uuid PRIMARY KEY, email text UNIQUE NOT NULL, password_hash text NOT NULL,
        session_version bigint NOT NULL DEFAULT 0, reset_hash text, reset_until timestamptz,
        created_at timestamptz NOT NULL DEFAULT now()
    )""")
    op.execute("""CREATE TABLE user_preferences (
        owner_id uuid PRIMARY KEY REFERENCES users ON DELETE CASCADE,
        theme text NOT NULL DEFAULT 'system' CHECK(theme IN ('system','light','dark')),
        inference text NOT NULL DEFAULT 'local' CHECK(inference IN ('local','cloud')),
        created_at timestamptz NOT NULL DEFAULT now()
    )""")
    op.execute("""CREATE TABLE api_tokens (
        id uuid PRIMARY KEY, owner_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
        label text NOT NULL, token_hash text NOT NULL UNIQUE, scopes text[] NOT NULL,
        expires_at timestamptz NOT NULL, revoked_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now()
    )""")
    op.execute("CREATE INDEX api_tokens_owner ON api_tokens(owner_id)")
    for table in ("users", "user_preferences", "api_tokens"):
        column = "id" if table == "users" else "owner_id"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY own ON {table} TO doclens_app USING
          ({column} = nullif(current_setting('doclens.owner',true),'')::uuid)""")
        op.execute(f"GRANT SELECT,INSERT,UPDATE,DELETE ON {table} TO doclens_app")
    op.execute("""CREATE FUNCTION public.account_id(address text) RETURNS uuid
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog
        AS 'SELECT id FROM public.users WHERE email = address'""")
    op.execute("REVOKE ALL ON FUNCTION public.account_id(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION public.account_id(text) TO doclens_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION public.account_id(text)")
    op.execute("DROP TABLE api_tokens, user_preferences, users")
