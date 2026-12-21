"""Siguiente franja de un escaneo programado: diaria, semanal y cambios de hora (web 3.16)."""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from app.domain.projects.errors import ProjectForbiddenError
from app.domain.schedules.service import ScheduleIn, _code_of, next_run

MADRID = ZoneInfo("Europe/Madrid")


def at(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)  # type: ignore[misc]


@pytest.mark.parametrize(
    ("frequency", "weekday", "after", "expected"),
    [
        ("daily", None, at(2026, 12, 11, 0, 0), at(2026, 12, 11, 1, 0)),  # hoy, aún no ha llegado
        ("daily", None, at(2026, 12, 11, 1, 0), at(2026, 12, 12, 1, 0)),  # justo a la hora: la siguiente
        ("weekly", 0, at(2026, 12, 11, 0, 0), at(2026, 12, 14, 1, 0)),  # viernes → lunes
        ("weekly", 4, at(2026, 12, 11, 2, 0), at(2026, 12, 18, 1, 0)),  # viernes ya pasado → el siguiente
        ("daily", None, at(2027, 3, 27, 2, 0), at(2027, 3, 28, 1, 0)),  # 02:00 no existe: cae en las 03:00
        ("daily", None, at(2027, 10, 30, 2, 0), at(2027, 10, 31, 0, 0)),  # 02:00 se repite: la primera
        ("daily", None, at(2027, 10, 31, 0, 0), at(2027, 11, 1, 1, 0)),  # y no vuelve a dispararse ese día
    ],
)
def test_next_run(frequency: str, weekday: int | None, after: datetime, expected: datetime) -> None:
    assert next_run(frequency, weekday, 2, after, MADRID) == expected


def test_weekday_goes_only_with_weekly() -> None:
    with pytest.raises(ValueError, match="semanal"):
        ScheduleIn(frequency="daily", weekday=1, hour=2)
    with pytest.raises(ValueError, match="semanal"):
        ScheduleIn(frequency="weekly", hour=2)


def test_error_code_from_class_name() -> None:
    assert _code_of(ProjectForbiddenError()) == "project_forbidden"
