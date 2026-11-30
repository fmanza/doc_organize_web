from __future__ import annotations

import base64
import hashlib

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

THEME_SCRIPT = 'var palette=__md_get("__palette")'


def _sha256(body: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(body.encode("utf-8")).digest()).decode("ascii") + "'"


@pytest.fixture
def docs_client(settings: Settings) -> TestClient:
    docs = settings.docs_dir
    (docs / "guides" / "escaneo").mkdir(parents=True)
    (docs / "assets").mkdir()
    (docs / "index.html").write_text(
        f'<!doctype html><title>inicio</title><script id="__config" type="application/json">{{"a":1}}</script>'
        f'<script src="assets/bundle.js"></script><script>{THEME_SCRIPT}</script>',
        encoding="utf-8",
    )
    (docs / "guides" / "escaneo" / "index.html").write_text("<title>escaneo</title>", encoding="utf-8")
    (docs / "404.html").write_text("<title>no está</title>", encoding="utf-8")
    (docs / "assets" / "bundle.js").write_text("console.log(1)", encoding="utf-8")
    (docs.parent / "secreto.txt").write_text("no", encoding="utf-8")
    return TestClient(create_app(settings))


def test_docs_root_redirects_to_trailing_slash(docs_client: TestClient) -> None:
    response = docs_client.get("/docs", follow_redirects=False)

    assert response.status_code == 308
    assert response.headers["Location"] == "/docs/"


def test_docs_index_is_public(docs_client: TestClient) -> None:
    response = docs_client.get("/docs/")

    assert response.status_code == 200
    assert "<title>inicio</title>" in response.text


def test_folder_serves_its_index(docs_client: TestClient) -> None:
    response = docs_client.get("/docs/guides/escaneo/")

    assert response.status_code == 200
    assert "<title>escaneo</title>" in response.text


def test_assets_are_served(docs_client: TestClient) -> None:
    assert docs_client.get("/docs/assets/bundle.js").text == "console.log(1)"


def test_missing_page_serves_site_404(docs_client: TestClient) -> None:
    response = docs_client.get("/docs/no/existe/")

    assert response.status_code == 404
    assert "<title>no está</title>" in response.text


def test_path_traversal_is_not_served(docs_client: TestClient) -> None:
    response = docs_client.get("/docs/..%2Fsecreto.txt")

    assert response.status_code == 404
    assert response.text != "no"


def test_csp_allows_only_theme_inline_scripts_by_hash(docs_client: TestClient) -> None:
    csp = docs_client.get("/docs/").headers["Content-Security-Policy"]

    assert f"script-src 'self' {_sha256(THEME_SCRIPT)};" in csp
    assert "'unsafe-inline'" not in csp.split("script-src", 1)[1].split(";", 1)[0]
    assert "frame-ancestors 'none'" in csp
    assert docs_client.get("/docs/no/").headers["Content-Security-Policy"] == csp
    assert docs_client.get("/docs", follow_redirects=False).headers["Content-Security-Policy"] == csp


def test_docs_csp_does_not_leak_to_api(docs_client: TestClient) -> None:
    assert "sha256" not in docs_client.get("/api/health").headers["Content-Security-Policy"]


def test_without_built_site_docs_are_not_mounted(settings: Settings) -> None:
    client = TestClient(create_app(settings))

    assert client.get("/docs/").status_code == 404
