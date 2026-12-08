# tests/integration/test_migrations.py
"""
Alembic migrations: upgrade a scratch database to head, check the schema
matches the SQLAlchemy models exactly, and downgrade back to base.
"""
import uuid

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

import app.models  # noqa: F401
from app.core.config import settings
from app.database import Base


@pytest.fixture
def scratch_db_url():
    url = make_url(settings.DATABASE_URL)
    name = f"migr_{uuid.uuid4().hex[:10]}"
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    scratch = url.set(database=name).render_as_string(hide_password=False)
    try:
        yield scratch
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def _config(db_url: str) -> Config:
    cfg = Config("alembic.ini")
    cfg.attributes["database_url"] = db_url
    cfg.attributes["configure_logger"] = False
    return cfg


def test_upgrade_matches_models_and_downgrades(scratch_db_url):
    cfg = _config(scratch_db_url)
    command.upgrade(cfg, "head")

    engine = create_engine(scratch_db_url)
    try:
        with engine.connect() as conn:
            diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
            assert diff == [], f"Models and migrations differ: {diff}"
            tables = set(inspect(conn).get_table_names())
            assert set(Base.metadata.tables) | {"alembic_version"} <= tables

        command.downgrade(cfg, "base")
        with engine.connect() as conn:
            assert set(inspect(conn).get_table_names()) == {"alembic_version"}
    finally:
        engine.dispose()


def test_upgrade_over_tables_created_by_create_all(scratch_db_url):
    """Databases created by the old create_all startup must upgrade cleanly."""
    engine = create_engine(scratch_db_url)
    try:
        Base.metadata.create_all(bind=engine)
        cfg = _config(scratch_db_url)
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
        assert version == ScriptDirectory.from_config(cfg).get_current_head()
    finally:
        engine.dispose()
