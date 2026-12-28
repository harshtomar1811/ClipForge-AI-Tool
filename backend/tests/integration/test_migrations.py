"""Migrations must work in both directions on both databases."""

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from clipforge.core.config import Settings
from clipforge.db import migrations
from clipforge.db.models import Clip, Job, JobQueue, MediaAsset, Project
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
        assert {"jobs", "projects", "media_assets", "app_settings"} <= set(
            inspect(engine).get_table_names()
        )
        assert migrations.applied_revision(engine) == migrations.latest_revision()

        migrations.downgrade(url)
        assert set(inspect(engine).get_table_names()) <= {"alembic_version"}

        migrations.upgrade(url)
        assert migrations.applied_revision(engine) == migrations.latest_revision()
    finally:
        engine.dispose()


def test_task_1_jobs_survive_the_upgrade_and_keep_their_rules(url: str) -> None:
    """Your database already holds self-test jobs when 0002 runs."""
    migrations.upgrade(url, "0001")
    engine = create_database_engine(url)
    columns = "id, stage, queue, stage_key, status, progress, message, attempt, max_attempts"
    row = f"'{'a' * 32}', 'self_test', 'gpu', 'old', 'completed', 1, 'Finished', 1, 3"
    insert = (
        f"INSERT INTO jobs ({columns}, params, created_at) VALUES ({row}, '{{}}', '2026-12-24')"
    )
    try:
        with engine.begin() as connection:
            connection.execute(text(insert))
        migrations.upgrade(url)
        for revision in ("0002", "0001"):
            if revision == "0001":
                migrations.downgrade(url, "0001")
            with engine.connect() as connection:
                assert connection.scalar(text("SELECT status FROM jobs")) == "completed"
                assert connection.scalar(text("SELECT cancel_requested FROM jobs")) in (0, False)
            with pytest.raises(IntegrityError), engine.begin() as connection:
                connection.execute(text("UPDATE jobs SET status = 'nonsense'"))
            with pytest.raises(IntegrityError), engine.begin() as connection:
                connection.execute(text("UPDATE jobs SET progress = 2"))
    finally:
        engine.dispose()


def test_task_2_projects_survive_the_upgrade(url: str) -> None:
    """Your database already holds projects with files when 0003 runs."""
    migrations.upgrade(url, "0002")
    engine = create_database_engine(url)
    project, asset = "a" * 32, "b" * 32
    date = "'2026-12-26'"
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO projects (id, title, source_type, source_name, import_options,"
                    " created_at, updated_at)"
                    f" VALUES ('{project}', 'Talk', 'upload', 'talk.mp4', '{{}}', {date}, {date})"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO media_assets (id, project_id, kind, path, size_bytes, details,"
                    f" created_at) VALUES ('{asset}', '{project}', 'audio', 'x', 1, '{{}}', {date})"
                )
            )
        migrations.upgrade(url)
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT kind FROM media_assets")) == "audio"
            # No transcript was asked for, so none is made without your choice.
            assert connection.scalar(text("SELECT language FROM projects")) is None
        change = "UPDATE media_assets SET kind = '{}'"
        with engine.begin() as connection:
            connection.execute(text(change.format("words")))
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(text(change.format("nonsense")))

        migrations.downgrade(url, "0002")
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT title FROM projects")) == "Talk"
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO media_assets (id, project_id, kind, path, size_bytes, details,"
                    f" created_at) VALUES ('{asset}', '{project}', 'words', 'x', 1, '{{}}', {date})"
                )
            )
    finally:
        engine.dispose()


def test_task_3_transcripts_survive_the_upgrade(url: str) -> None:
    """Your corrections and checks stay, and no sentence has a star yet."""
    migrations.upgrade(url, "0003")
    engine = create_database_engine(url)
    project, transcript, segment = "a" * 32, "b" * 32, "c" * 32
    date = "'2026-12-27'"
    try:
        with engine.begin() as connection:
            for statement in (
                "INSERT INTO projects (id, title, source_type, source_name, import_options,"
                " created_at, updated_at)"
                f" VALUES ('{project}', 'Talk', 'upload', 'talk.mp4', '{{}}', {date}, {date})",
                "INSERT INTO transcripts (id, project_id, version, language, duration_ms, marks,"
                f" runs, created_at) VALUES ('{transcript}', '{project}', 1, 'hi', 9, '[]', '[]',"
                f" {date})",
                "INSERT INTO transcript_segments (id, transcript_id, position, start_ms, end_ms,"
                " text, original_text, confidence, is_checked)"
                f" VALUES ('{segment}', '{transcript}', 0, 0, 9, 'सही', 'सहि', 0.5, {{true}})",
            ):
                true = "1" if engine.dialect.name == "sqlite" else "true"
                connection.execute(text(statement.replace("{true}", true)))
        migrations.upgrade(url)
        query = text("SELECT text, is_checked, is_starred FROM transcript_segments")
        with engine.connect() as connection:
            row = connection.execute(query).one()
            assert (row[0], bool(row[1]), bool(row[2])) == ("सही", True, False)
        migrations.downgrade(url, "0003")
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT text FROM transcript_segments")) == "सही"
    finally:
        engine.dispose()


def test_task_4_clips_survive_the_upgrade(url: str) -> None:
    """Accepted clips stay, and none of them has a vertical frame yet."""
    migrations.upgrade(url, "0004")
    engine = create_database_engine(url)
    project, clip, date = "a" * 32, "b" * 32, "'2026-12-28'"
    try:
        with engine.begin() as connection:
            for statement in (
                "INSERT INTO projects (id, title, source_type, source_name, import_options,"
                " created_at, updated_at)"
                f" VALUES ('{project}', 'Talk', 'upload', 'talk.mp4', '{{}}', {date}, {date})",
                "INSERT INTO clips (id, project_id, title, start_ms, end_ms, created_at)"
                f" VALUES ('{clip}', '{project}', 'Oven', 5, 9, {date})",
                "INSERT INTO media_assets (id, project_id, kind, path, size_bytes, details,"
                " created_at)"
                f" VALUES ('{clip}', '{project}', 'preview', 'x', 1, '{{}}', {date})",
            ):
                connection.execute(text(statement))
        migrations.upgrade(url)
        with Session(engine) as session:
            saved = session.scalars(select(Clip)).one()
            assert (saved.title, saved.framing, saved.crop_parts) == ("Oven", None, [])
            assert session.scalars(select(MediaAsset.kind)).all() == ["preview"]
        migrations.downgrade(url, "0004")
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT title FROM clips")) == "Oven"
    finally:
        engine.dispose()


def test_deleting_a_project_deletes_its_rows(url: str) -> None:
    migrations.upgrade(url)
    engine = create_database_engine(url)
    try:
        with Session(engine) as session, session.begin():
            project = Project(title="Talk", source_type="upload", source_name="talk.mp4")
            project.assets.append(MediaAsset(kind="source", path="x", size_bytes=1, details={}))
            project.jobs.append(Job(stage="audio", queue="cpu", stage_key="k"))
            session.add(project)
        with Session(engine) as session, session.begin():
            session.delete(session.scalars(select(Project)).one())
        with Session(engine) as session:
            assert session.scalars(select(MediaAsset)).all() == []
            assert session.scalars(select(Job)).all() == []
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
