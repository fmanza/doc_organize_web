"""Ajuste «cómo buscan las reglas las palabras clave» del proyecto (3.20.0): por defecto como siempre, también en los
proyectos nuevos; solo lo cambia el propietario y queda en la auditoría."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditEntry, Location, Project, User
from tests.conftest import login_as, project_payload


@pytest.fixture
def url(user_client: TestClient, project_locations: dict[str, Location]) -> str:
    response = user_client.post("/api/v1/projects", json=project_payload(project_locations))
    assert response.status_code == 201, response.text
    assert response.json()["keyword_match"] == "substring"
    return f"/api/v1/projects/{response.json()['id']}"


def test_existing_projects_keep_searching_as_before(url: str, db: Session) -> None:
    old = Project(tenant_id=1, name="Antiguo", source_subpaths=[], destination_subpath="", status="deleted")
    db.add(old)
    db.commit()
    db.refresh(old)
    assert old.keyword_match == "substring"
    assert Project.__table__.c.keyword_match.server_default.arg == "substring"


def test_the_owner_changes_it_and_it_is_audited(user_client: TestClient, url: str, db: Session) -> None:
    response = user_client.patch(url, json={"keyword_match": "word"})

    assert response.status_code == 200, response.text
    assert response.json()["keyword_match"] == "word"
    assert user_client.get(url).json()["keyword_match"] == "word"
    assert any((e.details or {}).get("fields") == ["keyword_match"] for e in db.scalars(select(AuditEntry)))
    assert user_client.patch(url, json={"keyword_match": "otra"}).status_code == 422
    assert user_client.patch(url, json={"name": "Otro nombre"}).json()["keyword_match"] == "word"


@pytest.mark.parametrize("role", ["viewer", "editor"])
def test_only_the_owner_changes_it(
    user_client: TestClient, url: str, make_user: Callable[..., User], role: str
) -> None:
    member = make_user("miembro")
    user_client.post(f"{url}/members", json={"user_id": member.id, "role": role})

    assert login_as(user_client, "miembro").patch(url, json={"keyword_match": "word"}).status_code == 403
