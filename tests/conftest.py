import os
import secrets
import time
from contextlib import ExitStack
from tempfile import TemporaryDirectory
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from psycopg import sql


def pytest_configure(config: pytest.Config) -> None:
    stack = ExitStack()
    config.add_cleanup(stack.close)
    password = secrets.token_hex(24)
    db = "test_" + uuid4().hex
    pg_host = redis_host = "127.0.0.1"
    if "TEST_PG_PORT" in os.environ:
        pg_port = int(os.environ["TEST_PG_PORT"])
        redis_port = int(os.environ["TEST_REDIS_PORT"])
        password = os.environ["TEST_ADMIN_PASSWORD"]
    else:
        from testcontainers.core.container import DockerContainer

        pg = stack.enter_context(
            DockerContainer("pgvector/pgvector:pg17")
            .with_env("POSTGRES_PASSWORD", password)
            .with_exposed_ports(5432)
        )
        redis = stack.enter_context(DockerContainer("redis:7.4-alpine").with_exposed_ports(6379))
        pg_host, pg_port = pg.get_container_host_ip(), int(pg.get_exposed_port(5432))
        redis_host, redis_port = redis.get_container_host_ip(), int(redis.get_exposed_port(6379))
    for attempt in range(60):
        try:
            admin = stack.enter_context(
                psycopg.connect(
                    host=pg_host,
                    port=pg_port,
                    user="postgres",
                    password=password,
                    dbname="postgres",
                    autocommit=True,
                    connect_timeout=2,
                )
            )
            break
        except psycopg.OperationalError:
            if attempt == 59:
                raise
            time.sleep(0.5)
    admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db)))
    stack.callback(
        admin.execute, sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(db))
    )
    os.environ.update(
        STORAGE_DIR=stack.enter_context(TemporaryDirectory(prefix="doclens-test-files-")),
        LOG_DIR=stack.enter_context(TemporaryDirectory(prefix="doclens-test-logs-")),
        JOBS_INLINE="true",
        AUTH_RATE_LIMIT="200",
        POSTGRES_PASSWORD=password,
        POSTGRES_USER="postgres",
        POSTGRES_HOST=pg_host,
        POSTGRES_DB=db,
        POSTGRES_PORT=str(pg_port),
        APP_DB_PASSWORD=secrets.token_hex(24),
        REDIS_URL=f"redis://{redis_host}:{redis_port}/13",
        PRODUCTION="false",
        REGISTRATION_OPEN="true",
    )
    command.upgrade(Config("alembic.ini"), "head")
    # Exercise the downgrade only on the empty disposable test database.
    command.downgrade(Config("alembic.ini"), "base")
    command.upgrade(Config("alembic.ini"), "head")
