"""Documentos, visor de salidas y búsqueda (Fase 5) en la API, con cachés reales de doc_organize (``CacheManager``)
y un índice de pasajes real (3.9.0). Las exportaciones como runs: lanzar (roles y parámetros); el trabajo, en
``tests/jobs/test_export_operation.py``."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from doc_organize import CacheEntry, CacheManager, ConversionStatus, DocumentStatus
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.models import Location, User
from app.domain.documents import service as documents
from app.domain.passages import build as passage_build
from app.domain.passages import store as passages
from app.domain.projects.service import state_dir
from app.domain.scan.state import CONVERSION_DIR, folder_cache
from app.integrations.doc_organize.conversion_json import read_conversion_json
from tests.conftest import login_as, project_payload


def write_cache(cache_db: Path, entries: list[CacheEntry]) -> None:
    """Caché de doc_organize con ``entries`` (como la deja un escaneo)."""
    cache_db.parent.mkdir(parents=True, exist_ok=True)

    async def _save() -> None:
        async with CacheManager(cache_db) as cache:
            await cache.save_entries(entries)

    asyncio.run(_save())


def entry(path: Path, *, status: str = "success", error: str | None = None) -> CacheEntry:
    return CacheEntry(
        file_path=str(path),
        sha256_hash="0" * 64,
        timestamp=time.time(),
        status=DocumentStatus.NEW,
        conversion_status=ConversionStatus(status),
        error_message=error,
        error_retry_count=1 if error else 0,
    )


@pytest.fixture
def project(user_client: TestClient, project_locations: dict[str, Location], migrated: Settings) -> dict[str, object]:
    response = user_client.post(
        "/api/v1/projects", json=project_payload(project_locations, source_subpaths=["2024", "2025"])
    )
    assert response.status_code == 201, response.text
    body = dict(response.json())
    source = Path(project_locations["source"].container_path)
    state = state_dir(migrated, int(body["id"]))  # type: ignore[arg-type]
    write_cache(
        folder_cache(state, "2024"),
        [
            entry(source / "2024" / "factura.txt"),
            entry(source / "2024" / "facturas" / "enero .pdf"),
            entry(source / "2024" / "roto.pdf", status="error", error=f"No se pudo abrir {source}/2024/roto.pdf"),
        ],
    )
    write_cache(folder_cache(state, "2025"), [entry(source / "2025" / "Café.docx")])
    return body


def conversion(migrated: Settings) -> Path:
    path = migrated.locations_root / "salidas" / "Proyecto A" / CONVERSION_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


# --- documentos --------------------------------------------------------------------------------------------------


def test_subfolders_and_subfolder_filter(user_client: TestClient, project: dict[str, object]) -> None:
    """3.4.0 (doc_organize 2.9.0): subcarpetas reales de una carpeta de origen y filtro por ellas."""
    base = f"/api/v1/projects/{project['id']}/documents"

    listed = user_client.get(f"{base}/subfolders", params={"folder": "2024"})
    inside = user_client.get(base, params={"folder": "2024", "subfolder": "facturas"}).json()

    assert listed.status_code == 200, listed.text
    assert listed.json()["items"] == [{"name": "facturas", "path": "facturas", "count": 1}]
    assert inside["total"] == 1
    assert inside["items"][0]["path"].endswith("enero .pdf")
    assert user_client.get(f"{base}/subfolders", params={"folder": "2024", "parent": "facturas"}).json() == {
        "items": []
    }
    assert user_client.get(f"{base}/mime-types", params={"folder": "2024", "subfolder": "facturas"}).status_code == 200
    # «""» es la raíz de la carpeta: no filtra.
    assert user_client.get(base, params={"folder": "2024", "subfolder": ""}).json()["total"] == 3


def test_documents_leave_out_the_effective_exclusion(
    user_client: TestClient, project: dict[str, object], project_locations: dict[str, Location]
) -> None:
    """ADR-017 y G47 (doc_organize 3.2.0): lo excluido que siga en la caché no se lista ni cuenta, tampoco en los
    tipos ni en las subcarpetas."""
    source = Path(project_locations["source"].container_path)
    (source / "2024" / "facturas").mkdir(parents=True, exist_ok=True)
    base = f"/api/v1/projects/{project['id']}"

    before = user_client.get(f"{base}/documents").json()
    saved = user_client.put(
        f"{base}/exclusions",
        json={"excluded": ["2024/facturas"], "ignore_patterns": ["*.txt"], "exclude_system_folders": False},
    )
    after = user_client.get(f"{base}/documents").json()
    folders = user_client.get(f"{base}/documents/subfolders", params={"folder": "2024"}).json()
    types = user_client.get(f"{base}/documents/mime-types").json()

    assert before["total"] == 4
    assert saved.status_code == 200, saved.text
    assert after["total"] == 2
    assert sorted(row["path"] for row in after["items"]) == ["Café.docx", "roto.pdf"]
    assert folders == {"items": []}
    assert "text/plain" not in {item["mime_type"] for item in types["items"]}


def test_subfolder_needs_one_source_folder_and_a_valid_path(
    user_client: TestClient, project: dict[str, object]
) -> None:
    base = f"/api/v1/projects/{project['id']}/documents"

    several = user_client.get(f"{base}/subfolders")  # el proyecto tiene 2024 y 2025
    unsafe = user_client.get(base, params={"folder": "2024", "subfolder": "../2025"})

    assert several.status_code == 422 and several.json()["code"] == "subfolder_invalid"
    assert user_client.get(base, params={"subfolder": "facturas"}).json()["code"] == "subfolder_invalid"
    assert unsafe.status_code == 422 and unsafe.json()["code"] == "subfolder_invalid"


@pytest.mark.posix_paths
def test_documents_span_the_caches_of_all_folders(
    user_client: TestClient, project: dict[str, object], migrated: Settings
) -> None:
    base = f"/api/v1/projects/{project['id']}/documents"

    first = user_client.get(base, params={"limit": 2}).json()
    second = user_client.get(base, params={"limit": 2, "offset": 2}).json()

    assert first["total"] == second["total"] == 4
    rows = first["items"] + second["items"]
    assert [(r["folder"], r["path"]) for r in rows] == [
        ("2024", "factura.txt"),
        ("2024", "facturas/enero .pdf"),
        ("2024", "roto.pdf"),
        ("2025", "Café.docx"),
    ]
    assert rows[1]["output_path"] == "2024/facturas/enero.md"
    assert rows[2]["output_path"] is None and rows[2]["error_message"] == "No se pudo abrir «Origen»/2024/roto.pdf"
    assert str(migrated.locations_root) not in str(rows)


def test_documents_search_and_folder_filter(user_client: TestClient, project: dict[str, object]) -> None:
    base = f"/api/v1/projects/{project['id']}/documents"

    found = user_client.get(base, params={"search": "CAFÉ"}).json()
    only_2024 = user_client.get(base, params={"folder": "2024"}).json()
    unknown = user_client.get(base, params={"folder": "otra"})

    assert [r["path"] for r in found["items"]] == ["Café.docx"] and found["total"] == 1
    # G22: la búsqueda mira la ruta relativa a la carpeta, no la del servidor («origen» es la carpeta de la ubicación).
    assert user_client.get(base, params={"search": "origen"}).json()["total"] == 0
    errors = user_client.get(base, params={"conversion_status": "error"}).json()
    assert [r["path"] for r in errors["items"]] == ["roto.pdf"] and errors["total"] == 1
    assert user_client.get(base, params={"conversion_status": "otro"}).status_code == 422
    assert only_2024["total"] == 3
    assert unknown.status_code == 422 and unknown.json()["code"] == "folder_not_saved"


@pytest.mark.posix_paths
def test_documents_sort_across_folders_like_one_cache(user_client: TestClient, project: dict[str, object]) -> None:
    """web 1.3.0 (doc_organize 1.2.0, G40): con varias carpetas y otro orden, las páginas de cada caché se mezclan con el
    criterio de la librería (empates por ruta) y la paginación sigue siendo coherente."""
    base = f"/api/v1/projects/{project['id']}/documents"

    retries = user_client.get(base, params={"sort": "error_retry_count", "order": "desc"}).json()
    by_path = user_client.get(base, params={"sort": "path", "order": "desc"}).json()
    first = user_client.get(base, params={"sort": "path", "order": "desc", "limit": 2}).json()
    second = user_client.get(base, params={"sort": "path", "order": "desc", "limit": 2, "offset": 2}).json()

    assert [r["path"] for r in retries["items"]] == ["roto.pdf", "factura.txt", "facturas/enero .pdf", "Café.docx"]
    expected = ["Café.docx", "roto.pdf", "facturas/enero .pdf", "factura.txt"]
    assert [r["path"] for r in by_path["items"]] == expected
    assert [r["path"] for r in first["items"] + second["items"]] == expected
    assert retries["total"] == by_path["total"] == 4


def test_documents_sort_within_one_folder(user_client: TestClient, project: dict[str, object]) -> None:
    base = f"/api/v1/projects/{project['id']}/documents"

    body = user_client.get(base, params={"folder": "2024", "sort": "conversion_status", "order": "desc"}).json()

    assert [r["path"] for r in body["items"]][0] == "factura.txt"  # «success» antes que «error» en descendente
    assert body["items"][-1]["path"] == "roto.pdf"
    assert user_client.get(base, params={"sort": "sha256"}).status_code == 422


def test_documents_need_membership(
    user_client: TestClient, project: dict[str, object], make_user: Callable[..., User]
) -> None:
    make_user("lectora")
    reader_user = make_user("otra")
    assert (
        user_client.post(
            f"/api/v1/projects/{project['id']}/members", json={"user_id": reader_user.id, "role": "viewer"}
        ).status_code
        == 201
    )

    assert login_as(user_client, "otra").get(f"/api/v1/projects/{project['id']}/documents").status_code == 200
    assert login_as(user_client, "lectora").get(f"/api/v1/projects/{project['id']}/documents").status_code == 404


def test_documents_show_file_metadata_and_the_owner_only_to_owners(
    user_client: TestClient,
    project: dict[str, object],
    project_locations: dict[str, Location],
    migrated: Settings,
    make_user: Callable[..., User],
) -> None:
    """web 1.5.0 (doc_organize 1.5.0): tipo, creación y permisos para todos; el propietario, dato personal, solo para
    owner (o admin)."""
    source = Path(project_locations["source"].container_path)
    state = state_dir(migrated, int(project["id"]))  # type: ignore[arg-type]
    document = entry(source / "2025" / "Café.docx").model_copy(
        update={
            "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "created_time": 1_700_000_000.0,
            "file_permissions": "640",
            "owner_name": "EMPRESA\\ana",
        }
    )
    write_cache(folder_cache(state, "2025"), [document])
    viewer = make_user("lector")
    user_client.post(f"/api/v1/projects/{project['id']}/members", json={"user_id": viewer.id, "role": "viewer"})
    base = f"/api/v1/projects/{project['id']}/documents"

    (as_owner,) = user_client.get(base, params={"folder": "2025"}).json()["items"]
    (as_viewer,) = login_as(user_client, "lector").get(base, params={"folder": "2025"}).json()["items"]

    assert as_owner["mime_type"].endswith("wordprocessingml.document")
    assert as_owner["created_at"].startswith("2023-11-14T22:13:20")
    assert as_owner["file_permissions"] == "640"
    assert as_owner["owner_name"] == "EMPRESA\\ana"
    assert as_viewer["file_permissions"] == "640"
    assert as_viewer["owner_name"] is None


@pytest.fixture
def typed(project: dict[str, object], project_locations: dict[str, Location], migrated: Settings) -> str:
    """Las dos cachés con tipo MIME, creación y propietario (doc_organize 1.5.0); devuelve la URL de la lista."""
    source = Path(project_locations["source"].container_path)
    state = state_dir(migrated, int(project["id"]))  # type: ignore[arg-type]
    pdf, text = "application/pdf", "text/plain"
    for folder in ("2024", "2025"):  # sustituye las de ``project``
        folder_cache(state, folder).unlink()
    write_cache(
        folder_cache(state, "2024"),
        [
            entry(source / "2024" / "factura.txt").model_copy(
                update={"mime_type": text, "created_time": 3.0, "owner_name": "bea"}
            ),
            entry(source / "2024" / "roto.pdf").model_copy(
                update={"mime_type": pdf, "created_time": 1.0, "owner_name": "Carlos"}
            ),
            entry(source / "2024" / "sin_tipo.bin"),
        ],
    )
    write_cache(
        folder_cache(state, "2025"),
        [
            entry(source / "2025" / "Café.pdf").model_copy(
                update={"mime_type": pdf, "created_time": 2.0, "owner_name": "Ana"}
            )
        ],
    )
    return f"/api/v1/projects/{project['id']}/documents"


def test_documents_filter_by_one_or_several_mime_types(user_client: TestClient, typed: str) -> None:
    """web 1.6.0 (doc_organize 1.6.0, G43): igualdad exacta; el parámetro se repite para varios tipos."""
    pdfs = user_client.get(typed, params={"mime_type": "application/pdf"}).json()
    both = user_client.get(typed, params={"mime_type": ["application/pdf", "text/plain"]}).json()

    assert sorted(item["path"] for item in pdfs["items"]) == ["Café.pdf", "roto.pdf"] and pdfs["total"] == 2
    assert both["total"] == 3
    assert user_client.get(typed, params={"mime_type": "application"}).json()["total"] == 0


def test_documents_sort_by_type_and_creation_across_folders(user_client: TestClient, typed: str) -> None:
    by_creation = user_client.get(typed, params={"sort": "created_at"}).json()["items"]
    by_type = user_client.get(typed, params={"sort": "mime_type", "order": "desc"}).json()["items"]

    # Los que no tienen el dato, al final (como la librería).
    assert [item["path"] for item in by_creation] == ["roto.pdf", "Café.pdf", "factura.txt", "sin_tipo.bin"]
    # Empate entre los dos PDF: por ruta completa ascendente (2024 antes que 2025), también en descendente.
    assert [item["path"] for item in by_type] == ["factura.txt", "roto.pdf", "Café.pdf", "sin_tipo.bin"]


def test_owners_sort_by_owner_without_case_and_others_get_403(
    user_client: TestClient, typed: str, project: dict[str, object], make_user: Callable[..., User]
) -> None:
    viewer = make_user("lector")
    user_client.post(f"/api/v1/projects/{project['id']}/members", json={"user_id": viewer.id, "role": "viewer"})

    items = user_client.get(typed, params={"sort": "owner_name"}).json()["items"]
    denied = login_as(user_client, "lector").get(typed, params={"sort": "owner_name"})

    assert [item["owner_name"] for item in items] == ["Ana", "bea", "Carlos", None]
    # El orden dejaría deducir el propietario a quien no ve la columna (S3).
    assert denied.status_code == 403
    assert denied.json()["code"] == "owner_order_forbidden"
    assert login_as(user_client, "lector").get(typed, params={"sort": "mime_type"}).status_code == 200


def test_mime_types_add_up_the_caches_of_every_folder(user_client: TestClient, typed: str) -> None:
    body = user_client.get(f"{typed}/mime-types").json()
    only_2025 = user_client.get(f"{typed}/mime-types", params={"folder": "2025"}).json()
    searched = user_client.get(f"{typed}/mime-types", params={"search": "factura"}).json()

    assert body["items"] == [{"mime_type": "application/pdf", "count": 2}, {"mime_type": "text/plain", "count": 1}]
    assert only_2025["items"] == [{"mime_type": "application/pdf", "count": 1}]
    assert searched["items"] == [{"mime_type": "text/plain", "count": 1}]


def test_type_and_subfolder_counts_follow_the_partial_filter(
    user_client: TestClient, project: dict[str, object], project_locations: dict[str, Location], migrated: Settings
) -> None:
    """web 3.23.0 (doc_organize 4.3.0, G80): los recuentos son los de la lista que se ve."""
    source = Path(project_locations["source"].container_path)
    cache_db = folder_cache(state_dir(migrated, int(project["id"])), "2024")  # type: ignore[arg-type]
    cache_db.unlink()
    pdf, text = {"mime_type": "application/pdf"}, {"mime_type": "text/plain"}
    write_cache(
        cache_db,
        [
            entry(source / "2024" / "actas" / "cortada.pdf").model_copy(update=pdf | {"partial": True}),
            entry(source / "2024" / "actas" / "entera.pdf").model_copy(update=pdf | {"partial": False}),
            entry(source / "2024" / "obras" / "nota.txt").model_copy(update=text),
        ],
    )
    base = f"/api/v1/projects/{project['id']}/documents"

    def counts(**params: str) -> tuple[int, dict[str, int], dict[str, int]]:
        query = {"folder": "2024", **params}
        types = user_client.get(f"{base}/mime-types", params=query).json()["items"]
        folders = user_client.get(f"{base}/subfolders", params=query).json()["items"]
        return (
            user_client.get(base, params=query).json()["total"],
            {item["mime_type"]: item["count"] for item in types},
            {item["name"]: item["count"] for item in folders},
        )

    assert counts() == (3, {"application/pdf": 2, "text/plain": 1}, {"actas": 2, "obras": 1})
    assert counts(partial="true") == (1, {"application/pdf": 1}, {"actas": 1})
    assert counts(partial="false") == (2, {"application/pdf": 1, "text/plain": 1}, {"actas": 1, "obras": 1})


def test_mime_types_of_a_project_without_scan_are_empty(
    user_client: TestClient, project_locations: dict[str, Location]
) -> None:
    created = user_client.post("/api/v1/projects", json=project_payload(project_locations)).json()

    assert user_client.get(f"/api/v1/projects/{created['id']}/documents/mime-types").json() == {"items": []}


def test_project_without_scan_has_no_documents(user_client: TestClient, project_locations: dict[str, Location]) -> None:
    created = user_client.post("/api/v1/projects", json=project_payload(project_locations, name="Nuevo")).json()

    assert user_client.get(f"/api/v1/projects/{created['id']}/documents").json() == {"items": [], "total": 0}


# --- visor -------------------------------------------------------------------------------------------------------


def test_output_is_served_with_a_fixed_type(
    user_client: TestClient, project: dict[str, object], migrated: Settings
) -> None:
    folder = conversion(migrated) / "2024" / "facturas"
    folder.mkdir(parents=True)
    (folder / "enero.md").write_text("# Enero\n\n<script>alert(1)</script>", encoding="utf-8")
    (folder / "img" / "enero").mkdir(parents=True)
    (folder / "img" / "enero" / "p1.png").write_bytes(b"\x89PNG\r\n\x1a\n")

    md = user_client.get(f"/api/v1/projects/{project['id']}/outputs", params={"path": "2024/facturas/enero.md"})
    png = user_client.get(
        f"/api/v1/projects/{project['id']}/outputs", params={"path": "2024/facturas/img/enero/p1.png"}
    )

    assert md.status_code == 200 and md.text.startswith("# Enero")
    assert md.headers["content-type"] == "text/markdown; charset=utf-8"
    assert md.headers["x-content-type-options"] == "nosniff"
    assert md.headers["content-security-policy"].startswith("default-src 'none'")
    assert md.headers["cache-control"] == "private, no-store"
    assert png.headers["content-type"] == "image/png"


def test_json_output_hides_the_container_path(
    user_client: TestClient, project: dict[str, object], migrated: Settings
) -> None:
    """3.0: un JSON de doc_organize < 0.12.0 (``source_path`` absoluta, G23) muestra solo el nombre del fichero."""
    folder = conversion(migrated) / "2024"
    folder.mkdir()
    source = "/data/locations/origen/2024/factura.txt"
    (folder / "factura.json").write_text(json.dumps({"source_path": source, "title": "factura"}), encoding="utf-8")

    response = user_client.get(f"/api/v1/projects/{project['id']}/outputs", params={"path": "2024/factura.json"})

    assert response.status_code == 200 and response.headers["content-type"] == "application/json"
    assert response.json() == {"source_path": "factura.txt", "title": "factura"}
    assert "/data/locations" not in response.text and "origen" not in response.text
    # Desde doc_organize 0.12.0 (G23) la ruta ya viene relativa a la carpeta escaneada: se le antepone la carpeta.
    (folder / "nota.json").write_text(json.dumps({"source_path": "notas/nota.html"}), encoding="utf-8")
    relative = user_client.get(f"/api/v1/projects/{project['id']}/outputs", params={"path": "2024/nota.json"})
    assert relative.json() == {"source_path": "2024/notas/nota.html"}
    assert response.headers["x-content-type-options"] == "nosniff"


def test_output_rejects_paths_types_and_sizes(
    user_client: TestClient, project: dict[str, object], migrated: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = conversion(migrated)
    (root / "2024").mkdir()
    (root / "2024" / "dibujo.svg").write_text("<svg onload='alert(1)'/>", encoding="utf-8")
    (root / "2024" / "grande.md").write_text("x" * 100, encoding="utf-8")
    (migrated.locations_root / "salidas" / "Proyecto A" / "fuera.md").write_text("secreto", encoding="utf-8")
    base = f"/api/v1/projects/{project['id']}/outputs"
    monkeypatch.setattr(documents, "MAX_OUTPUT_BYTES", 10)

    assert user_client.get(base, params={"path": "../fuera.md"}).status_code == 400
    assert user_client.get(base, params={"path": "/etc/passwd.md"}).status_code == 400
    assert user_client.get(base, params={"path": "2024/dibujo.svg"}).json()["code"] == "output_type_not_allowed"
    assert user_client.get(base, params={"path": "2024/no-existe.md"}).json()["code"] == "output_not_found"
    assert user_client.get(base, params={"path": "2024/grande.md"}).json()["code"] == "output_too_large"


@pytest.mark.skipif(sys.platform == "win32", reason="enlaces simbólicos")
def test_output_does_not_follow_links_outside(
    user_client: TestClient, project: dict[str, object], migrated: Settings
) -> None:
    root = conversion(migrated)
    secret = migrated.locations_root / "origen" / "2024" / "secreto.md"
    secret.write_text("no", encoding="utf-8")
    os.symlink(secret, root / "enlace.md")

    response = user_client.get(f"/api/v1/projects/{project['id']}/outputs", params={"path": "enlace.md"})

    assert response.status_code == 404


# --- búsqueda ----------------------------------------------------------------------------------------------------


def _write_output(root: Path, rel: str, text: str, source_path: str | None = "", *, sections: int = 1) -> None:
    """Salida con su JSON de conversión (sin JSON no se indexa, 3.9.0). ``source_path=""``: ``<nombre>.pdf``; ``None``:
    sin JSON. El cuerpo tras el título va en ``sections`` fragmentos con secciones distintas."""
    markdown = root / rel
    markdown.parent.mkdir(parents=True, exist_ok=True)
    markdown.write_text(text, encoding="utf-8")
    if source_path is None:
        return
    title, _, body = text.partition("\n\n")
    words = body.split(" ")
    size = max(1, -(-len(words) // sections))
    chunks = [
        {"text": " ".join(words[i : i + size]), "headings": [f"Sección {i}"], "page_numbers": [1]}
        for i in range(0, len(words), size)
    ]
    payload = {"source_path": source_path or f"{markdown.stem}.pdf", "title": title.lstrip("# "), "chunks": chunks}
    markdown.with_suffix(".json").write_text(json.dumps(payload), encoding="utf-8")


def _index(migrated: Settings, project: dict[str, object]) -> Path:
    state = state_dir(migrated, int(project["id"]))  # type: ignore[call-overload]
    passages.update(state, conversion(migrated), folders=["2024", "2025"], read_json=read_conversion_json)
    return state


def test_search_finds_words_in_the_converted_markdown(
    user_client: TestClient, project: dict[str, object], migrated: Settings
) -> None:
    root = conversion(migrated)
    _write_output(root, "2024/factura.md", "# Factura de enero\n\nImporte de la luz: 120 euros.")
    _write_output(root, "2025/acta.md", "# Acta\n\nReunión sobre la luz del portal.")
    _write_output(root, "2025/sin_json.md", "# Sin JSON\n\nluz", source_path=None)
    base = f"/api/v1/projects/{project['id']}/search"

    before = user_client.get(base, params={"q": "luz"}).json()
    _index(migrated, project)
    both = user_client.get(base, params={"q": "luz"}).json()
    accents = user_client.get(base, params={"q": "reunion"}).json()
    in_2024 = user_client.get(base, params={"q": "luz", "folder": "2024"}).json()
    syntax = user_client.get(base, params={"q": 'luz OR "portal NEAR( title:*'})

    assert before == {"items": [], "total": 0, "indexed_at": None, "index_status": "missing", "truncated_total": 0}
    assert both["total"] == 2 and both["indexed_at"] is not None and both["index_status"] == "ready"
    assert both["items"][0]["truncated"] is False
    assert {h["output_path"] for h in both["items"]} == {"2024/factura.md", "2025/acta.md"}
    assert "luz" in both["items"][0]["snippet"]
    assert [h["title"] for h in accents["items"]] == ["Acta"]
    assert [h["output_path"] for h in in_2024["items"]] == ["2024/factura.md"]
    assert syntax.status_code == 200
    assert user_client.get(base, params={"q": "luz", "folder": "otra"}).json()["code"] == "folder_not_saved"
    assert user_client.get(base, params={"q": ""}).status_code == 422


def test_search_applies_the_effective_exclusion(
    user_client: TestClient, project: dict[str, object], migrated: Settings, project_locations: dict[str, Location]
) -> None:
    """Chat fase 11 (ADR-017): lo excluido no aparece, no cuenta y no suma truncados, aunque siga en el índice."""
    root = conversion(migrated)
    _write_output(root, "2024/privado/nomina.md", "# Nómina\n\nluz", source_path="privado/nomina.pdf")
    _write_output(root, "2024/temporal.md", "# Temporal\n\nluz", source_path="temporal.tmp")
    _write_output(root, "2024/viejo.md", "# Viejo\n\nluz", source_path="/srv/abs/viejo.pdf")  # JSON antiguo
    _write_output(root, "2025/acta.md", "# Acta\n\nluz", source_path="acta.docx")
    source = Path(project_locations["source"].container_path)
    (source / "2024" / "privado").mkdir(parents=True, exist_ok=True)
    _index(migrated, project)
    base = f"/api/v1/projects/{project['id']}"

    before = user_client.get(f"{base}/search", params={"q": "luz"}).json()
    saved = user_client.put(
        f"{base}/exclusions",
        json={"excluded": ["2024/privado"], "ignore_patterns": ["*.tmp"], "exclude_system_folders": False},
    )
    after = user_client.get(f"{base}/search", params={"q": "luz"}).json()

    assert before["total"] == 4
    assert saved.status_code == 200, saved.text
    assert after["total"] == 2
    assert {h["output_path"] for h in after["items"]} == {"2024/viejo.md", "2025/acta.md"}


def test_search_tells_missing_building_and_truncated_apart(
    user_client: TestClient, project: dict[str, object], migrated: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = conversion(migrated)
    _write_output(root, "2024/largo.md", "# Largo\n\nluz " + "x" * 50, sections=2)
    _write_output(root, "2024/corto.md", "# Corto\n\nluz")
    base = f"/api/v1/projects/{project['id']}/search"
    monkeypatch.setattr(passage_build, "MAX_DOCUMENT_CHARS", 20)

    state = _index(migrated, project)
    ready = user_client.get(base, params={"q": "luz"}).json()
    pointer = passages.passages_dir(state) / passages.POINTER
    pointer.unlink()
    (passages.passages_dir(state) / passages.BUILDING_MARK).write_text("g1.db", encoding="utf-8")
    building = user_client.get(base, params={"q": "luz"}).json()
    (passages.passages_dir(state) / passages.BUILDING_MARK).unlink()
    missing = user_client.get(base, params={"q": "luz"}).json()

    assert ready["index_status"] == "ready" and ready["truncated_total"] == 1
    assert {h["output_path"]: h["truncated"] for h in ready["items"]} == {"2024/largo.md": True, "2024/corto.md": False}
    assert building["index_status"] == "building" and building["items"] == []
    assert missing["index_status"] == "missing" and missing["items"] == []


def test_search_of_another_project_is_404(
    user_client: TestClient, project: dict[str, object], make_user: Callable[..., User]
) -> None:
    make_user("ajena")
    other = login_as(user_client, "ajena")

    assert other.get(f"/api/v1/projects/{project['id']}/search", params={"q": "luz"}).status_code == 404


# --- exportaciones como runs -------------------------------------------------------------------------------------


def test_any_member_exports_but_only_editors_reindex(
    user_client: TestClient, project: dict[str, object], make_user: Callable[..., User]
) -> None:
    reader_user = make_user("lector")
    user_client.post(f"/api/v1/projects/{project['id']}/members", json={"user_id": reader_user.id, "role": "viewer"})
    reader = login_as(user_client, "lector")
    runs = f"/api/v1/projects/{project['id']}/runs"

    preview = reader.post(runs, json={"operation": "export_zip", "dry_run": True})
    xlsx = reader.post(runs, json={"operation": "export_xlsx", "kind": "errors"})
    bad_kind = reader.post(runs, json={"operation": "export_xlsx", "kind": "todo"})
    reindex_reader = reader.post(runs, json={"operation": "search_index"})
    reindex_owner = user_client.post(runs, json={"operation": "search_index"})

    assert preview.status_code == 202 and preview.json()["params"]["dry_run"] is True
    assert xlsx.status_code == 202 and xlsx.json()["queue"] == "cpu"
    assert bad_kind.status_code == 422
    assert reindex_reader.status_code == 403
    assert reindex_owner.status_code == 202
    # Reindexar escribe el índice de pasajes: no coincide con un escaneo (que también reindexa al terminar).
    assert user_client.post(runs, json={"operation": "scan"}).json()["code"] == "write_locked"
