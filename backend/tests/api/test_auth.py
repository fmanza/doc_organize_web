from __future__ import annotations

import logging
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import AuditEntry, Tenant, User, UserSession
from tests.conftest import ADMIN_PASSWORD, USER_PASSWORD, do_login, login_as


def _csrf(client: TestClient) -> str:
    token: str = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return token


def _login(client: TestClient, username: str, password: str) -> int:
    response = client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}, headers={"X-CSRF-Token": _csrf(client)}
    )
    return response.status_code


def test_login_sets_session_and_csrf_cookies_with_flags(client: TestClient, user: User) -> None:
    csrf = _csrf(client)
    response = client.post(
        "/api/v1/auth/login", json={"username": "ana", "password": USER_PASSWORD}, headers={"X-CSRF-Token": csrf}
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["id"], body["username"], body["display_name"]) == (user.id, "ana", "Ana")
    assert body["tenant"]["slug"] == body["acting_tenant"]["slug"] == "default"
    assert body["role"]["builtin"] == "user" and body["permissions"] == ["projects.create"]
    assert body["is_instance_admin"] is False
    cookies = response.headers.get_list("set-cookie")
    session_cookie = next(c for c in cookies if c.startswith("__Host-dow_session=")).lower()
    csrf_cookie = next(c for c in cookies if c.startswith("__Host-dow_csrf=")).lower()
    for flag in ("httponly", "secure", "samesite=lax", "path=/"):
        assert flag in session_cookie
    assert "secure" in csrf_cookie
    assert "httponly" not in csrf_cookie


def test_me_requires_session(client: TestClient) -> None:
    response = client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert response.headers["content-type"].startswith("application/problem+json")


def test_me_returns_current_user(user_client: TestClient) -> None:
    assert user_client.get("/api/v1/auth/me").json()["username"] == "ana"


@pytest.mark.parametrize("username", ["ana", "nadie"])
def test_bad_credentials_give_same_generic_401(client: TestClient, user: User, username: str) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": "no-es-la-buena"},
        headers={"X-CSRF-Token": _csrf(client)},
    )

    assert response.status_code == 401
    assert response.json()["title"] == "Credenciales no válidas"
    assert "__Host-dow_session" not in client.cookies


def test_inactive_user_cannot_login(client: TestClient, user: User, db: Session) -> None:
    user.is_active = False
    db.commit()

    assert _login(client, "ana", USER_PASSWORD) == 401


def test_malformed_stored_hash_is_401_not_500(
    client: TestClient, user: User, db: Session, caplog: pytest.LogCaptureFixture
) -> None:
    user.password_hash = "$argon2id$v=19$m=65536,t=3,p=4$roto$roto"
    db.commit()

    with caplog.at_level(logging.WARNING):
        assert _login(client, "ana", USER_PASSWORD) == 401

    assert "$roto$" not in caplog.text
    db.refresh(user)
    assert user.failed_attempts == 1


def test_login_without_csrf_is_forbidden(client: TestClient, user: User) -> None:
    client.get("/api/v1/auth/csrf")

    response = client.post("/api/v1/auth/login", json={"username": "ana", "password": USER_PASSWORD})

    assert response.status_code == 403


def test_csrf_header_must_match_cookie(client: TestClient, user: User) -> None:
    client.get("/api/v1/auth/csrf")

    response = client.post(
        "/api/v1/auth/login", json={"username": "ana", "password": USER_PASSWORD}, headers={"X-CSRF-Token": "otro"}
    )

    assert response.status_code == 403


def test_injected_csrf_cookie_is_rejected_with_session(user_client: TestClient) -> None:
    # Fijar cookie y cabecera al mismo valor no basta: con sesión se exige HMAC(clave, token_de_sesión).
    user_client.cookies.delete("__Host-dow_csrf")
    user_client.cookies.set("__Host-dow_csrf", "inyectado")

    response = user_client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "inyectado"})

    assert response.status_code == 403


def test_csrf_endpoint_returns_session_bound_token_when_logged_in(user_client: TestClient) -> None:
    assert _csrf(user_client) == user_client.headers["X-CSRF-Token"]


def test_login_rotates_previous_session(client: TestClient, user: User, db: Session) -> None:
    do_login(client, "ana", USER_PASSWORD)
    first = client.cookies["__Host-dow_session"]
    do_login(client, "ana", USER_PASSWORD)

    assert client.cookies["__Host-dow_session"] != first
    assert len(db.scalars(select(UserSession).where(UserSession.user_id == user.id)).all()) == 1


def test_session_token_is_not_stored_in_clear(user_client: TestClient, db: Session) -> None:
    token = user_client.cookies["__Host-dow_session"]

    assert token not in db.scalars(select(UserSession.token_hash)).all()


def test_logout_deletes_session_and_cookies(user_client: TestClient, db: Session) -> None:
    response = user_client.post("/api/v1/auth/logout")

    assert response.status_code == 204
    assert db.scalars(select(UserSession)).all() == []
    assert user_client.get("/api/v1/auth/me").status_code == 401


def test_logout_requires_session(client: TestClient) -> None:
    assert client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": _csrf(client)}).status_code == 401


def test_change_password_revokes_other_sessions(client: TestClient, user: User) -> None:
    other = TestClient(client.app, base_url="https://testserver")
    do_login(other, "ana", USER_PASSWORD)
    do_login(client, "ana", USER_PASSWORD)

    response = client.post(
        "/api/v1/auth/password",
        json={"current_password": USER_PASSWORD, "new_password": "nueva-frase-de-paso"},
    )

    assert response.status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 200
    assert other.get("/api/v1/auth/me").status_code == 401
    assert _login(other, "ana", "nueva-frase-de-paso") == 200


def test_change_password_rejects_wrong_current_and_weak_new(user_client: TestClient) -> None:
    wrong = user_client.post(
        "/api/v1/auth/password", json={"current_password": "no-es", "new_password": "nueva-frase-de-paso"}
    )
    weak = user_client.post("/api/v1/auth/password", json={"current_password": USER_PASSWORD, "new_password": "corta"})

    assert wrong.status_code == 400
    assert weak.status_code == 400
    assert "al menos" in weak.json()["detail"]


def _change(client: TestClient, current: str, new: str = "nueva-frase-de-paso") -> Response:
    return client.post("/api/v1/auth/password", json={"current_password": current, "new_password": new})


def test_change_password_renews_the_session_and_its_cookies(user_client: TestClient, db: Session, user: User) -> None:
    old_session = user_client.cookies["__Host-dow_session"]
    old_csrf = user_client.headers["X-CSRF-Token"]
    user.failed_attempts = 2
    db.commit()

    changed = _change(user_client, USER_PASSWORD)

    assert changed.status_code == 204
    cookies = [c.lower() for c in changed.headers.get_list("set-cookie")]
    session_cookie = next(c for c in cookies if c.startswith("__host-dow_session="))
    assert all(flag in session_cookie for flag in ("httponly", "secure", "samesite=lax"))
    assert user_client.cookies["__Host-dow_session"] != old_session
    assert user_client.get("/api/v1/auth/me").status_code == 200
    # El token CSRF va ligado a la sesión: el de antes ya no vale y el de la cookie nueva, sí.
    assert user_client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": old_csrf}).status_code == 403
    stolen = TestClient(user_client.app, base_url="https://testserver", cookies={"__Host-dow_session": old_session})
    assert stolen.get("/api/v1/auth/me").status_code == 401
    db.refresh(user)
    assert user.failed_attempts == 0
    assert db.scalar(select(func.count()).select_from(UserSession)) == 1
    new_csrf = user_client.cookies["__Host-dow_csrf"]
    assert user_client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": new_csrf}).status_code == 204


def test_guessing_the_password_with_a_session_locks_the_account_and_closes_it(
    user_client: TestClient, migrated: Settings, db: Session, user: User
) -> None:
    other = login_as(user_client, "ana")
    for _ in range(migrated.login_max_attempts - 1):
        assert _change(user_client, "no-es").status_code == 400

    last = _change(user_client, "no-es")

    assert last.status_code == 401 and "bloqueada" in last.json()["detail"]
    assert user_client.get("/api/v1/auth/me").status_code == 401  # la sesión que probaba se cierra
    assert _login(TestClient(user_client.app, base_url="https://testserver"), "ana", USER_PASSWORD) == 401
    # Otra sesión de la cuenta sigue abierta, pero bloqueada no puede probar: ni la contraseña buena vale, y la
    # respuesta es la misma que con una errónea.
    good, bad = _change(other, USER_PASSWORD), _change(other, "no-es")
    assert good.status_code == bad.status_code == 400
    assert {**good.json(), "request_id": ""} == {**bad.json(), "request_id": ""}
    assert other.get("/api/v1/auth/me").status_code == 200
    lockouts = db.scalars(select(AuditEntry).where(AuditEntry.action == "auth.lockout")).all()
    assert [e.target_id for e in lockouts] == [str(user.id)]


def test_login_and_password_change_share_the_failure_count(
    user_client: TestClient, migrated: Settings, user: User
) -> None:
    outside = TestClient(user_client.app, base_url="https://testserver")
    for _ in range(migrated.login_max_attempts - 1):
        assert _login(outside, "ana", "no-es-la-buena") == 401

    assert _change(user_client, "no-es").status_code == 401
    assert user_client.get("/api/v1/auth/me").status_code == 401


def test_change_password_keeps_the_tenant_chosen_by_an_instance_admin(
    admin_client: TestClient, make_tenant: Callable[..., Tenant]
) -> None:
    tenant = make_tenant("otro")
    assert admin_client.put("/api/v1/auth/tenant", json={"tenant_id": tenant.id}).status_code == 200

    assert _change(admin_client, ADMIN_PASSWORD).status_code == 204

    assert admin_client.get("/api/v1/auth/me").json()["acting_tenant"]["id"] == tenant.id


def test_password_change_requires_session(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/password",
        json={"current_password": "a", "new_password": "b"},
        headers={"X-CSRF-Token": _csrf(client)},
    )

    assert response.status_code == 401


def test_login_validation_error_does_not_echo_password(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "", "password": "secreto-visible"},
        headers={"X-CSRF-Token": _csrf(client)},
    )

    assert response.status_code == 422
    assert "secreto-visible" not in response.text


def test_passwords_never_logged_nor_audited(
    client: TestClient, user: User, db: Session, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    _login(client, "ana", "clave-erronea-xyz")
    do_login(client, "ana", USER_PASSWORD)

    assert "Inicio de sesión rechazado" in caplog.text
    assert "clave-erronea-xyz" not in caplog.text
    assert USER_PASSWORD not in caplog.text
    assert client.cookies["__Host-dow_session"] not in caplog.text
    details = " ".join(str(e.details) for e in db.scalars(select(AuditEntry)).all())
    assert "clave-erronea-xyz" not in details
    assert USER_PASSWORD not in details


def test_login_success_and_failure_are_audited(client: TestClient, user: User, db: Session) -> None:
    _login(client, "nadie", "lo-que-sea")
    do_login(client, "ana", USER_PASSWORD)

    entries = db.scalars(select(AuditEntry).where(AuditEntry.action == "auth.login").order_by(AuditEntry.id)).all()
    assert [(e.outcome, e.actor_user_id) for e in entries] == [("failure", None), ("success", user.id)]
    # Sin el nombre probado: un usuario inexistente puede ser una contraseña tecleada en el campo equivocado.
    assert entries[0].details == {"reason": "unknown_user"}


def test_health_stays_public(client: TestClient) -> None:
    assert client.get("/api/health").status_code == 200


# --- 2.3: tema de la interfaz por usuario ---------------------------------------------------------------------------


def test_me_color_scheme_defaults_to_system(user_client: TestClient) -> None:
    assert user_client.get("/api/v1/auth/me").json()["color_scheme"] == "auto"


@pytest.mark.parametrize("scheme", ["dark", "light", "auto"])
def test_update_preferences_saves_color_scheme(user_client: TestClient, db: Session, user: User, scheme: str) -> None:
    response = user_client.put("/api/v1/auth/me/preferences", json={"color_scheme": scheme})

    assert response.status_code == 200
    assert response.json()["color_scheme"] == scheme
    assert user_client.get("/api/v1/auth/me").json()["color_scheme"] == scheme
    db.refresh(user)
    assert user.color_scheme == scheme


def test_color_scheme_is_per_user(user_client: TestClient, admin: User) -> None:
    user_client.put("/api/v1/auth/me/preferences", json={"color_scheme": "dark"})

    other = login_as(user_client, admin.username, ADMIN_PASSWORD)
    assert other.get("/api/v1/auth/me").json()["color_scheme"] == "auto"


@pytest.mark.parametrize("body", [{"color_scheme": "sepia"}, {}, {"color_scheme": "dark", "user_id": 1}])
def test_update_preferences_rejects_invalid_body(user_client: TestClient, body: dict[str, object]) -> None:
    assert user_client.put("/api/v1/auth/me/preferences", json=body).status_code == 422


def test_update_preferences_requires_session_and_csrf(client: TestClient, user: User) -> None:
    assert client.put("/api/v1/auth/me/preferences", json={"color_scheme": "dark"}).status_code in (401, 403)

    do_login(client, user.username, USER_PASSWORD)
    del client.headers["X-CSRF-Token"]
    assert client.put("/api/v1/auth/me/preferences", json={"color_scheme": "dark"}).status_code == 403


def test_update_preferences_is_not_audited(user_client: TestClient, db: Session) -> None:
    before = db.scalar(select(func.count()).select_from(AuditEntry))

    user_client.put("/api/v1/auth/me/preferences", json={"color_scheme": "dark"})

    assert db.scalar(select(func.count()).select_from(AuditEntry)) == before


# --- 2.6: idioma de la interfaz por usuario -------------------------------------------------------------------------


def test_me_language_defaults_to_spanish(user_client: TestClient) -> None:
    assert user_client.get("/api/v1/auth/me").json()["language"] == "es"


@pytest.mark.parametrize("language", ["en", "es"])
def test_update_preferences_saves_language(user_client: TestClient, db: Session, user: User, language: str) -> None:
    response = user_client.put("/api/v1/auth/me/preferences", json={"language": language})

    assert response.status_code == 200
    assert response.json()["language"] == language
    assert response.json()["color_scheme"] == "auto"  # lo que no llega no cambia
    db.refresh(user)
    assert user.language == language


def test_update_preferences_saves_language_and_color_scheme_together(user_client: TestClient) -> None:
    body = user_client.put("/api/v1/auth/me/preferences", json={"language": "en", "color_scheme": "dark"}).json()

    assert (body["language"], body["color_scheme"]) == ("en", "dark")


def test_color_scheme_alone_keeps_the_language(user_client: TestClient) -> None:
    user_client.put("/api/v1/auth/me/preferences", json={"language": "en"})

    assert user_client.put("/api/v1/auth/me/preferences", json={"color_scheme": "light"}).json()["language"] == "en"


def test_language_is_per_user(user_client: TestClient, admin: User) -> None:
    user_client.put("/api/v1/auth/me/preferences", json={"language": "en"})

    other = login_as(user_client, admin.username, ADMIN_PASSWORD)
    assert other.get("/api/v1/auth/me").json()["language"] == "es"


@pytest.mark.parametrize("body", [{"language": "fr"}, {"language": None}, {"language": "EN"}])
def test_update_preferences_rejects_invalid_language(user_client: TestClient, body: dict[str, object]) -> None:
    assert user_client.put("/api/v1/auth/me/preferences", json=body).status_code == 422
