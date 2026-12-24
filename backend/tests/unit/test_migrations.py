"""Migraciones de Alembic desde la línea base ``0033`` de la 3.0 (ADR-018): sube, baja y rechaza BD anteriores a 2.7."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import CheckConstraint, inspect

from app.core.config import Settings
from app.db.base import Base
from app.db.migrations import UnsupportedRevisionError
from app.db.session import get_engine
from tests import schema_snapshot

BACKEND_DIR = Path(__file__).resolve().parents[2]
BASELINE = "0033"


def _config() -> Config:
    return Config(str(BACKEND_DIR / "alembic.ini"))


def test_single_head() -> None:
    assert len(ScriptDirectory.from_config(_config()).get_heads()) == 1


def test_the_chain_starts_at_the_0033_baseline() -> None:
    """La línea base conserva el id ``0033``: una BD de la 2.7.x o la 2.8.x ya está en ella."""
    script = ScriptDirectory.from_config(_config())
    (base,) = script.get_bases()
    assert base == BASELINE
    assert script.get_revision(BASELINE).down_revision is None


def test_0033_matches_the_schema_snapshot(settings: Settings) -> None:
    """La BD en ``0033`` es exactamente ``tests/fixtures/schema_0033.sql``, la que dejaba la cadena ``0001→0033``."""
    command.upgrade(_config(), schema_snapshot.REVISION)
    get_engine().dispose()

    assert schema_snapshot.dump(settings.data_dir / "config.db") == schema_snapshot.SNAPSHOT.read_text(encoding="utf-8")


def test_upgrade_and_downgrade(settings: Settings) -> None:
    config = _config()

    command.upgrade(config, "head")
    assert "alembic_version" in inspect(get_engine()).get_table_names()

    command.downgrade(config, "base")
    with get_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM alembic_version").scalar() == 0
    assert set(inspect(get_engine()).get_table_names()) == {"alembic_version"}

    command.upgrade(config, "head")
    assert "users" in inspect(get_engine()).get_table_names()


def test_a_2_8_database_is_already_at_the_baseline(settings: Settings) -> None:
    """Una ``config.db`` en ``0033`` (la de la 2.7.x/2.8.x) no ejecuta nada al subir a la línea base."""
    config = _config()
    command.upgrade(config, BASELINE)
    with get_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE tenants SET name = 'Mi organización' WHERE id = 1")

    command.upgrade(config, BASELINE)

    with get_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT name FROM tenants WHERE id = 1").scalar() == "Mi organización"


def test_a_database_older_than_2_7_is_rejected_without_its_path(settings: Settings) -> None:
    config = _config()
    command.upgrade(config, "head")
    with get_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE alembic_version SET version_num = '0029'")

    with pytest.raises(UnsupportedRevisionError) as caught:
        command.upgrade(config, "head")

    message = str(caught.value)
    assert "0029" in message and "2.8.x" in message
    assert str(settings.data_dir) not in message and "config.db" not in message


def test_projects_schema_matches_the_model(settings: Settings) -> None:
    """Sin test de deriva general: al menos ``projects`` (nulabilidad de las ubicaciones y CHECK de 2.3.1)."""
    command.upgrade(_config(), "head")
    engine = get_engine()
    columns = {c["name"]: c["nullable"] for c in inspect(engine).get_columns("projects")}
    model = Base.metadata.tables["projects"]
    for name in ("source_location_id", "destination_location_id"):
        assert columns[name] is model.c[name].nullable is True
    checks = {c["name"] for c in inspect(engine).get_check_constraints("projects")}
    expected = {c.name for c in model.constraints if isinstance(c, CheckConstraint)}
    assert expected <= checks
    assert "ck_projects_locations" in checks


def test_roundtrip_script_on_a_baseline_copy(settings: Settings, tmp_path: Path) -> None:
    """``scripts/migration_roundtrip.py`` sobre una copia en la línea base: sube (``3001``), baja y deja las mismas
    filas."""
    command.upgrade(_config(), BASELINE)
    get_engine().dispose()
    copy = tmp_path / "copia" / "config.db"
    copy.parent.mkdir()
    shutil.copy(settings.data_dir / "config.db", copy)

    result = subprocess.run(  # noqa: S603 - el script del propio repositorio
        [sys.executable, str(BACKEND_DIR / "scripts" / "migration_roundtrip.py"), str(copy)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        env={**{k: v for k, v in os.environ.items() if k != "DOW_DATA_DIR"}, "PYTHONIOENCODING": "utf-8"},
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert f"Revisión de partida: {BASELINE}" in result.stdout


_LEGACY_COLUMNS = (
    ("context_documents", "collision"),
    ("project_contexts", "collisions_count"),
    ("taxonomy_templates", "markdown_v1"),
)


def _columns(table: str) -> dict[str, dict[str, object]]:
    return {c["name"]: c for c in inspect(get_engine()).get_columns(table)}


def test_3001_drops_the_legacy_columns_and_logs_the_projects_with_collisions(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """3.0: ``3001`` borra las columnas heredadas y deja en el log los ids de los proyectos con colisiones (G30); la
    bajada las recrea como en ``0033`` (NOT NULL sin default, ``markdown_v1`` nula)."""
    config = _config()
    command.upgrade(config, BASELINE)
    with get_engine().begin() as conn:
        for project_id, collisions in ((7, 2), (8, 0), (9, 1)):
            conn.exec_driver_sql(
                "INSERT INTO projects (id, tenant_id, name, source_subpaths, destination_subpath, status, created_at,"
                " updated_at) VALUES (?, 1, ?, '[]', '', 'deleted', '2026-01-01', '2026-01-01')",
                (project_id, f"Proyecto {project_id}"),
            )
            conn.exec_driver_sql(
                "INSERT INTO project_contexts (project_id, output_folder_name, catalog_kind, documents_count,"
                " unclassified_count, failed_count, collisions_count, site_built, domains, built_at)"
                " VALUES (?, 'organizado', 'discover', 1, 0, 0, ?, 0, '[]', '2026-01-01')",
                (project_id, collisions),
            )
        conn.exec_driver_sql(
            "INSERT INTO context_documents (project_id, seq, title, folder, path, failed, collision)"
            " VALUES (7, 1, 'factura', '2024', 'factura.txt', 0, 1)"
        )
    capsys.readouterr()

    command.upgrade(config, "3001")

    log = capsys.readouterr().err
    assert "3001" in log and "7, 9" in log and "8" not in log.split("contexto:")[-1]
    for table, column in _LEGACY_COLUMNS:
        assert column not in _columns(table)
    with get_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT title FROM context_documents WHERE project_id = 7").scalar() == "factura"

    command.downgrade(config, BASELINE)

    for table, column in _LEGACY_COLUMNS:
        restored = _columns(table)[column]
        assert restored["nullable"] is (column == "markdown_v1")
        assert restored["default"] is None
    with get_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT collision FROM context_documents WHERE project_id = 7").scalar() == 0
        assert conn.exec_driver_sql("SELECT sum(collisions_count) FROM project_contexts").scalar() == 0


def test_3004_downgrade_with_ai_turns_and_chat_runs(settings: Settings) -> None:
    """La bajada de ``3004`` con datos: un turno con IA con su run (eventos, artefacto, uso de IA) y sus fuentes, y un
    turno sin IA que se conserva. No quedan filas huérfanas ni referencias a runs borrados."""
    from sqlalchemy import text
    from sqlalchemy.orm import Session

    from app.db import models

    config = _config()
    command.upgrade(config, "head")
    with Session(get_engine()) as db:
        role_id = db.execute(text("SELECT id FROM roles LIMIT 1")).scalar_one()
        user = models.User(username="ana", display_name="Ana", password_hash="x", role_id=role_id)
        project = models.Project(
            tenant_id=1, name="Proyecto", source_subpaths=[], destination_subpath="", status="deleted"
        )
        db.add_all([user, project])
        db.flush()
        run = models.Run(id="r-chat", project_id=project.id, operation="chat_answer", queue="chat", params={})
        kept_run = models.Run(id="r-cpu", project_id=project.id, operation="noop", queue="cpu", params={})
        db.add_all([run, kept_run])
        db.flush()
        conversation = models.Conversation(project_id=project.id, owner_id=user.id, title="Conversación")
        db.add(conversation)
        db.flush()
        ai_turn = models.ChatTurn(
            conversation_id=conversation.id,
            seq=2,
            client_turn_id="turno-ia-1",
            mode="ai",
            operation="answer",
            request={},
            result={},
            status="completed",
            run_id=run.id,
        )
        search_turn = models.ChatTurn(
            conversation_id=conversation.id,
            seq=1,
            client_turn_id="turno-0001",
            operation="search",
            request={},
            result={},
        )
        db.add_all([ai_turn, search_turn])
        db.flush()
        db.add_all(
            [
                models.RunEvent(run_id=run.id, seq=1, type="status", data={"status": "queued"}),
                models.Artifact(run_id=run.id, name="run.log", kind="log", rel_path="logs/run.log", content_type="x"),
                models.AiUsageRecord(run_id=run.id, operation="chat_answer", task="answer"),
                models.ChatTurnSource(
                    turn_id=ai_turn.id,
                    ordinal=1,
                    source_id="S1",
                    output="a.md",
                    title="A",
                    passage_id="p1",
                    section="",
                    kind="text",
                    quote="q",
                    snippet="q",
                    content_hash="h",
                ),
            ]
        )
        db.commit()

    command.downgrade(config, "3003")

    with get_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT id FROM runs").scalars().all() == ["r-cpu"]
        assert conn.exec_driver_sql("SELECT client_turn_id FROM chat_turns").scalars().all() == ["turno-0001"]
        for table in ("run_events", "artifacts", "chat_turn_sources"):
            assert conn.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar() == 0, table  # noqa: S608 - tablas fijas
        assert conn.exec_driver_sql("SELECT run_id FROM ai_usage").scalars().all() == [None]
        assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    command.upgrade(config, "head")


def test_3012_keeps_the_projects_and_what_hangs_from_them(settings: Settings) -> None:
    """``3012`` rehace la tabla ``projects`` (SQLite no añade un ``CHECK`` de otra forma): ni la subida ni la bajada
    pueden llevarse en cascada los miembros o las ejecuciones, y los proyectos que había quedan con ``substring``."""
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.orm import Session

    from app.db import models

    config = _config()
    command.upgrade(config, "head")
    with Session(get_engine()) as db:
        role_id = db.execute(text("SELECT id FROM roles LIMIT 1")).scalar_one()
        user = models.User(username="ana", display_name="Ana", password_hash="x", role_id=role_id)
        project = models.Project(
            tenant_id=1,
            name="Proyecto",
            source_subpaths=[],
            destination_subpath="",
            status="deleted",
            keyword_match="word",
        )
        db.add_all([user, project])
        db.flush()
        db.add(models.ProjectMember(project_id=project.id, user_id=user.id, role="owner"))
        db.add(models.Run(id="r-1", project_id=project.id, operation="noop", queue="cpu", params={}))
        db.commit()

    def _related() -> tuple[int, int, int]:
        with get_engine().connect() as conn:
            projects, members, runs = (
                conn.exec_driver_sql(sql).scalar_one()
                for sql in (
                    "SELECT count(*) FROM projects WHERE name = 'Proyecto'",
                    "SELECT count(*) FROM project_members m JOIN projects p ON p.id = m.project_id",
                    "SELECT count(*) FROM runs r JOIN projects p ON p.id = r.project_id",
                )
            )
            return projects, members, runs

    assert _related() == (1, 1, 1)
    command.downgrade(config, "3011")
    assert _related() == (1, 1, 1)
    assert "keyword_match" not in _columns("projects")

    command.upgrade(config, "head")
    assert _related() == (1, 1, 1)
    with get_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT keyword_match FROM projects").scalar_one() == "substring"
        with pytest.raises(IntegrityError):
            conn.exec_driver_sql("UPDATE projects SET keyword_match = 'otra'")
        conn.rollback()
