from alembic import context
from sqlalchemy import create_engine

from apps.api.database import database_url

target = context.config.attributes.get("database_url") or database_url(admin=True)
engine = create_engine(target, hide_parameters=True)
with engine.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
