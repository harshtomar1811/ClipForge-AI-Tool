"""Migrations must work in both directions on both databases."""

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from clipforge.core.config import Settings
from clipforge.db import migrations
from clipforge.db.models import Job, JobQueue
from clipforge.db.session import create_database_engine
from clipforge.services import jobs


@pytest.fixture(params=["sqlite", pytest.param("postgresql", marks=pytest.mark.postgres)])
def url(request: pytest.FixtureRequest, settings: Settings) -> str:
    if request.param == "postgresql":
        return str(request.getfixturevalue("postgres_url"))
    settings.create_directories()
    return settings.resolved_database_url


def test_up_down_and_up_again(url: str) -> None:
    engine = create_database_engine(url)
    try:
        migrations.upgrade(url)
        assert {"jobs", "app_settings"} <= set(inspect(engine).get_table_names())
        assert migrations.applied_revision(engine) == migrations.latest_revision()

        migrations.downgrade(url)
        assert set(inspect(engine).get_table_names()) <= {"alembic_version"}

        migrations.upgrade(url)
        assert migrations.applied_revision(engine) == migrations.latest_revision()
    finally:
        engine.dispose()


def test_the_migrations_match_the_table_classes(url: str) -> None:
    """Fails when a column is added in Python without a migration."""
    migrations.upgrade(url)
    engine = create_database_engine(url)
    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(connection, opts={"compare_type": True})
            assert compare_metadata(context, Job.metadata) == []
    finally:
        engine.dispose()


def test_job_rules_work_on_this_database(url: str) -> None:
    migrations.upgrade(url)
    engine = create_database_engine(url)
    try:
        with Session(engine) as session, session.begin():
            job, _ = jobs.create_job(
                session,
                stage="self_test",
                queue=JobQueue.CPU,
                params={"text": "नमस्ते"},
                stage_key="key",
                max_attempts=1,
            )
            claim = jobs.claim_job(session, job.id)
            assert claim is not None
            jobs.complete_job(session, claim, {"ok": True})
        with Session(engine) as session:
            saved = session.scalars(select(Job)).one()
            assert saved.params == {"text": "नमस्ते"}
            assert saved.created_at.tzinfo is not None
        with Session(engine) as session, pytest.raises(IntegrityError):
            session.add(Job(stage="x", queue="cpu", stage_key="other", status="nonsense"))
            session.commit()
    finally:
        engine.dispose()
