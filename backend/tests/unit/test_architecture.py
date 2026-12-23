"""Reglas de arquitectura comprobadas sobre el código (ADR-006, ``.ai/architecture.md``)."""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[2] / "app"
ANTI_CORRUPTION = APP_DIR / "integrations" / "doc_organize"


def _imported_roots(path: Path) -> set[str]:
    """Paquetes de primer nivel importados de forma absoluta por ``path``."""
    roots: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def test_only_anti_corruption_layer_imports_doc_organize() -> None:
    offenders = [
        str(p.relative_to(APP_DIR))
        for p in APP_DIR.rglob("*.py")
        if not p.is_relative_to(ANTI_CORRUPTION) and {"doc_organize", "docling"} & _imported_roots(p)
    ]

    assert offenders == [], f"Solo app/integrations/doc_organize puede importar doc_organize: {offenders}"


def test_domain_does_not_import_web_framework() -> None:
    offenders = [
        str(p.relative_to(APP_DIR))
        for p in (APP_DIR / "domain").rglob("*.py")
        if {"fastapi", "starlette"} & _imported_roots(p)
    ]

    assert offenders == [], f"app/domain no puede importar FastAPI ni Starlette: {offenders}"


def test_anti_corruption_layer_does_not_import_api_or_domain() -> None:
    offenders = []
    for path in ANTI_CORRUPTION.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        modules = [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        if any(m.startswith(("app.api", "app.domain")) for m in modules):
            offenders.append(str(path.relative_to(APP_DIR)))

    assert offenders == []


def test_api_and_worker_parent_do_not_load_doc_organize() -> None:
    """G15: la API y el proceso padre del worker no cargan doc_organize **al arrancar**; el subproceso del job (y el de
    capacidades) lo importan dentro de las funciones de la capa anticorrupción, y la API solo carga ``doc_organize.cache``
    al listar documentos (``test_listing_documents_never_loads_docling``)."""
    code = "import sys, app.main, app.jobs.worker; print(sorted(m for m in sys.modules if m.split('.')[0] in {'doc_organize', 'docling', 'torch'}))"
    completed = subprocess.run(  # noqa: S603 - intérprete actual con código fijo
        [sys.executable, "-c", code], cwd=APP_DIR.parent, capture_output=True, text=True, check=True
    )

    assert completed.stdout.strip() == "[]"


def test_listing_documents_never_loads_docling(tmp_path: Path) -> None:
    """Fase 5 (decisión del mantenedor): la API lee la caché con ``doc_organize.cache`` al usarla y calcula las salidas
    con ``doc_organize.projects.layout`` (G20), sin Docling ni torch."""
    code = "\n".join(
        [
            "import asyncio, sys, pathlib",
            "from app.integrations.doc_organize import cache",
            f"db = pathlib.Path({str(tmp_path / 'cache.db')!r})",
            "from doc_organize import CacheManager",
            "async def make():",
            "    async with CacheManager(db):",
            "        pass",
            "asyncio.run(make())",
            "root = pathlib.Path('/mnt/origen/2024')",
            "cache.count_documents(db, root=root); cache.documents_page(db, root=root, limit=1, offset=0)",
            "cache.output_paths('2024', 'a/b.pdf', include_extension=True)",
            "print(sorted(m for m in sys.modules if m.split('.')[0] in {'docling', 'torch'}))",
        ]
    )
    completed = subprocess.run(  # noqa: S603 - intérprete actual con código fijo
        [sys.executable, "-c", code], cwd=APP_DIR.parent, capture_output=True, text=True, check=True
    )

    assert completed.stdout.strip() == "[]"


def test_templates_manifest_and_site_paths_never_load_docling(tmp_path: Path) -> None:
    """Fase 7: la API valida plantillas y manifiestos (``parse_taxonomy_template``), lista las incluidas, valida la
    carpeta del contexto y calcula las rutas del sitio y del manifiesto (``ProjectLayout``) sin Docling ni torch."""
    code = "\n".join(
        [
            "import sys, pathlib",
            "from app.integrations.doc_organize import context",
            "context.builtin_templates(); context.builtin_template_markdown('calidad-iso9001'); context.builtin_template_aliases()",
            "context.parse_template(context.builtin_template_markdown('calidad-iso9001') or '')",
            "context.check_folder_name('organizado')",
            f"root = pathlib.Path({str(tmp_path)!r})",
            "context.manifest_file(root); context.site_dir(root)",
            "print(sorted(m for m in sys.modules if m.split('.')[0] in {'docling', 'torch'}))",
        ]
    )
    completed = subprocess.run(  # noqa: S603 - intérprete actual con código fijo
        [sys.executable, "-c", code], cwd=APP_DIR.parent, capture_output=True, text=True, check=True
    )

    assert completed.stdout.strip() == "[]"


#: Únicos módulos que usan el tenant inicial a propósito (alta del primer admin, borrado de tenants, auditoría y
#: valor por defecto de los modelos).
_DEFAULT_TENANT_ALLOWED = {
    "db/models.py",
    "domain/identity/audit.py",
    "domain/identity/users.py",
    "domain/tenancy/tenants.py",
    "cli.py",
}


def test_authorization_uses_permissions_and_the_active_tenant() -> None:
    """ADR-013: nada compara con el antiguo rol ``admin`` ni fija el tenant ``default`` fuera de los sitios previstos."""
    offenders: list[str] = []
    for path in APP_DIR.rglob("*.py"):
        rel = path.relative_to(APP_DIR).as_posix()
        text = path.read_text(encoding="utf-8")
        if '.role == "admin"' in text or '.role != "admin"' in text:
            offenders.append(f"{rel}: rol admin")
        if "DEFAULT_TENANT_ID" in text and rel not in _DEFAULT_TENANT_ALLOWED:
            offenders.append(f"{rel}: DEFAULT_TENANT_ID")

    assert offenders == [], offenders
