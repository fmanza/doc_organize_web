"""Copia de seguridad de ``config.db`` y de las cachés de doc_organize (mejora opcional de la Fase 5).

Usa la API de backup de SQLite (``sqlite3.Connection.backup``), que copia una base de datos en uso de forma coherente
(WAL incluido) sin parar la aplicación. Cada copia es una carpeta ``<destino>/<UTC>/`` con las bases de datos en las
mismas rutas relativas que en ``/data`` y un ``manifest.json`` con tamaño y SHA-256. ``search.db`` no se copia: se
regenera desde las salidas (run ``search_index``).

Las copias periódicas del worker (``periodic_backup``, 3.21.0) van aparte, en ``<destino>/auto/``: su rotación nunca
borra una copia hecha a mano.

La restauración (Fase 10) es ``restore_backup``: con la web y el worker parados, comprueba la copia, guarda cada base
de datos actual como ``<fichero>.pre-restore-<UTC>`` y vuelca encima la de la copia con la misma API de backup. Las
cachés que existan ahora y no estén en la copia no se tocan. Las migraciones las aplica el ``entrypoint`` al arrancar.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import shutil
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

from app import __version__
from app.core.config import Settings

BACKUPS_DIR: Final = "backups"
MANIFEST: Final = "manifest.json"
CONFIG_DB: Final = "config.db"
CACHE_DB: Final = "cache.db"
#: Copias periódicas, dentro de ``BACKUPS_DIR``.
AUTO_DIR: Final = "auto"
#: Espacio que debe quedar libre tras una copia periódica: están en el volumen de ``config.db``, y llenarlo pararía la
#: aplicación.
FREE_MARGIN_BYTES: Final = 512 * 1024 * 1024
#: Una copia periódica sin manifiesto de hace más de esto se quedó a medias (el worker se paró) y se borra.
ABANDONED_AFTER: Final = timedelta(hours=24)
_STAMP: Final = "%Y%m%dT%H%M%SZ"


@dataclass(frozen=True)
class BackupFile:
    """Base de datos copiada: ruta relativa a ``/data``, tamaño y SHA-256 de la copia."""

    path: str
    size: int
    sha256: str


def databases(settings: Settings) -> list[Path]:
    """``config.db`` y las ``cache.db`` de todas las carpetas de origen de todos los proyectos que existan."""
    data = settings.data_dir
    found = [data / CONFIG_DB] if (data / CONFIG_DB).is_file() else []
    projects = data / "projects"
    if projects.is_dir():
        found.extend(sorted(p for p in projects.rglob(CACHE_DB) if p.is_file() and not p.is_symlink()))
    return found


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    # ``mode=rw``: sin él, una caché borrada justo antes se volvería a crear vacía en el proyecto.
    uri = f"{source.absolute().as_uri()}?mode=rw"
    with closing(sqlite3.connect(uri, uri=True, timeout=30)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
        # La copia hereda WAL: en modo DELETE queda en un único fichero, sin -wal ni -shm al abrirla.
        dst.execute("PRAGMA journal_mode=DELETE")


def create_backup(settings: Settings, *, destination: Path | None = None, keep: int | None = None) -> Path:
    """Copia todas las bases de datos en una carpeta nueva y devuelve su ruta.

    Args:
        destination: Carpeta de las copias (por defecto ``/data/backups``). Conviene llevarlas después fuera del
            servidor: en el mismo volumen no protegen de su pérdida.
        keep: Copias que se conservan en ``destination`` (las más antiguas se borran); ``None`` = todas.

    Raises:
        FileExistsError: Ya hay una copia con la misma marca de tiempo (dos copias en el mismo segundo).
        OSError, sqlite3.Error: No se pudo copiar; la carpeta a medias se borra.
    """
    root = destination or settings.data_dir / BACKUPS_DIR
    target = root / datetime.now(UTC).strftime(_STAMP)
    # Solo el usuario de la aplicación: config.db lleva los hashes de las contraseñas y las sesiones. Con el modo de la
    # carpeta y no con ``umask``, que es de todo el proceso: en el worker la heredarían los jobs que arrancaran mientras.
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    target.mkdir(mode=0o700)
    try:
        files: list[BackupFile] = []
        for source in databases(settings):
            relative = source.relative_to(settings.data_dir).as_posix()
            copy = target / relative
            try:
                _copy(source, copy)
            except sqlite3.OperationalError:
                if source.name == CACHE_DB and not source.exists():  # se vació o se borró el proyecto mientras tanto
                    copy.unlink(missing_ok=True)
                    continue
                raise
            copy.chmod(0o600)
            files.append(BackupFile(path=relative, size=copy.stat().st_size, sha256=_sha256(copy)))
        manifest = {
            "created_at": datetime.now(UTC).isoformat(),
            "app_version": __version__,
            "files": [asdict(f) for f in files],
        }
        (target / MANIFEST).write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)  # sin manifiesto, prune no la vería nunca
        raise
    if keep is not None:
        prune(root, keep)
    return target


def backups(root: Path) -> list[Path]:
    """Copias de ``root`` (carpetas con ``manifest.json``), de la más antigua a la más reciente."""
    if not root.is_dir():
        return []
    return sorted(p for p in root.iterdir() if p.is_dir() and not p.is_symlink() and (p / MANIFEST).is_file())


def prune(root: Path, keep: int) -> list[Path]:
    """Borra las copias más antiguas de ``root`` hasta dejar ``keep``; devuelve las borradas."""
    old = backups(root)[: max(0, len(backups(root)) - keep)]
    for path in old:
        shutil.rmtree(path)
    return old


class BackupFailedError(Exception):
    """La copia periódica no se hizo; ``code`` es el motivo que se notifica (``backup_no_space``,
    ``backup_invalid`` o ``backup_failed``)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _required_bytes(settings: Settings) -> int:
    """Lo que ocupan ahora las bases de datos con su WAL: cota de lo que ocupará la copia."""
    total = 0
    for source in databases(settings):
        for path in (source, source.with_name(f"{source.name}-wal")):
            if path.is_file():
                total += path.stat().st_size
    return total


def started_copies(root: Path) -> list[tuple[datetime, Path]]:
    """Copias de ``root`` con la fecha de su nombre, de la más antigua a la más reciente, también las que no tienen
    manifiesto (en marcha o a medias). Lo que no se llame como una copia no sale."""
    found: list[tuple[datetime, Path]] = []
    for path in root.iterdir() if root.is_dir() else ():
        try:
            started = datetime.strptime(path.name, _STAMP).replace(tzinfo=UTC)
        except ValueError:
            continue
        if path.is_dir() and not path.is_symlink():
            found.append((started, path))
    return sorted(found)


def _remove_abandoned(root: Path) -> None:
    """Borra las copias que se quedaron a medias: sin manifiesto, ``prune`` no las ve y ocuparían sitio para siempre."""
    limit = datetime.now(UTC) - ABANDONED_AFTER
    for started, path in started_copies(root):
        if started < limit and not (path / MANIFEST).is_file():
            shutil.rmtree(path, ignore_errors=True)


def periodic_backup(settings: Settings, *, keep: int) -> Path:
    """Copia periódica en ``/data/backups/auto/``: mira el espacio, copia, comprueba la copia y borra las que sobran.

    Las anteriores solo se borran cuando la nueva ya está comprobada, así que hace falta sitio para ``keep`` + 1.

    Raises:
        BackupFailedError: No hay espacio, la copia no es correcta (se borra) o no se pudo hacer.
    """
    root = settings.data_dir / BACKUPS_DIR / AUTO_DIR
    try:
        (settings.data_dir / BACKUPS_DIR).mkdir(mode=0o700, exist_ok=True)
        root.mkdir(mode=0o700, exist_ok=True)
        _remove_abandoned(root)
        if shutil.disk_usage(root).free < _required_bytes(settings) + FREE_MARGIN_BYTES:
            raise BackupFailedError("backup_no_space")
        target = create_backup(settings, destination=root)
        if verify_backup(target):
            shutil.rmtree(target, ignore_errors=True)
            raise BackupFailedError("backup_invalid")
        prune(root, keep)
    except OSError as exc:
        raise BackupFailedError("backup_no_space" if exc.errno == errno.ENOSPC else "backup_failed") from exc
    except sqlite3.Error as exc:
        full = getattr(exc, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL
        raise BackupFailedError("backup_no_space" if full else "backup_failed") from exc
    return target


class RestoreError(Exception):
    """No se puede restaurar (copia no válida, destino fuera de ``/data`` o aplicación en marcha); mensaje apto."""


@dataclass(frozen=True)
class RestoreItem:
    """Base de datos que se restaura: ruta relativa a ``/data`` y si ya existe (se guarda antes como ``pre-restore``)."""

    path: str
    replaces: bool


def _restorable(relative: str) -> bool:
    """Solo ``config.db`` y ``projects/<id>/…/cache.db``: un manifiesto manipulado no escribe otra cosa en ``/data``."""
    parts = Path(relative).parts
    return relative == CONFIG_DB or (len(parts) >= 3 and parts[0] == "projects" and parts[-1] == CACHE_DB)


def restore_plan(settings: Settings, path: Path) -> list[RestoreItem]:
    """Lo que haría ``restore_backup`` (vista previa), tras comprobar la copia.

    Raises:
        RestoreError: La copia no es válida o lleva rutas que no son bases de datos de la aplicación.
    """
    problems = verify_backup(path)
    if problems:
        raise RestoreError("La copia no es válida: " + " ".join(problems))
    entries = json.loads((path / MANIFEST).read_text(encoding="utf-8"))["files"]
    data = settings.data_dir.resolve()
    items: list[RestoreItem] = []
    for entry in entries:
        relative = str(entry["path"])
        target = settings.data_dir / relative
        if not _restorable(relative) or not target.resolve().is_relative_to(data):
            raise RestoreError(f"La copia lleva una ruta que no es una base de datos de la aplicación: {relative}.")
        items.append(RestoreItem(path=relative, replaces=target.exists()))
    if not any(item.path == CONFIG_DB for item in items):
        raise RestoreError("La copia no tiene config.db.")
    return items


def _busy(settings: Settings) -> str | None:
    """Por qué no se puede restaurar ahora (runs en marcha o un worker vivo), o ``None``."""
    database = settings.data_dir / CONFIG_DB
    if not database.is_file():
        return None
    with closing(sqlite3.connect(f"file:{database.as_posix()}?mode=ro", uri=True, timeout=5)) as conn:
        try:
            running = conn.execute("SELECT count(*) FROM runs WHERE status = 'running'").fetchone()[0]
            workers = conn.execute(
                "SELECT count(*) FROM workers WHERE heartbeat_at >= datetime('now', ?)",
                (f"-{3 * settings.worker_heartbeat_seconds} seconds",),
            ).fetchone()[0]
        except sqlite3.OperationalError:  # BD sin migrar: nada en marcha
            return None
    if running:
        return f"Hay {running} ejecuciones en marcha."
    if workers:
        return "Hay un worker en marcha: para la web y el worker antes de restaurar."
    return None


def restore_backup(settings: Settings, path: Path) -> list[RestoreItem]:
    """Restaura la copia ``path`` sobre ``/data`` y devuelve lo restaurado.

    Raises:
        RestoreError: La copia no es válida o la aplicación está en marcha (no se ha tocado nada).
        OSError, sqlite3.Error: Fallo a medias; las bases de datos ya sustituidas tienen su ``pre-restore``.
    """
    items = restore_plan(settings, path)
    reason = _busy(settings)
    if reason:
        raise RestoreError(reason)
    stamp = datetime.now(UTC).strftime(_STAMP)
    previous = os.umask(0o077)
    try:
        for item in items:
            target = settings.data_dir / item.path
            if item.replaces:
                _copy(target, target.with_name(f"{target.name}.pre-restore-{stamp}"))
            target.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(path / item.path)) as src, closing(sqlite3.connect(target, timeout=30)) as dst:
                src.backup(dst)
    finally:
        os.umask(previous)
    return items


def verify_backup(path: Path) -> list[str]:
    """Problemas de una copia (vacío = correcta): ficheros que faltan, hash distinto o SQLite dañado."""
    manifest_path = path / MANIFEST
    if not manifest_path.is_file():
        return [f"Falta {MANIFEST}."]
    try:
        entries = json.loads(manifest_path.read_text(encoding="utf-8"))["files"]
    except ValueError, KeyError, TypeError:
        return [f"{MANIFEST} no es válido."]
    problems: list[str] = []
    base = path.resolve()
    for entry in entries:
        copy = path / entry["path"]
        if not copy.resolve().is_relative_to(base):
            problems.append(f"{entry['path']}: ruta fuera de la copia.")
            continue
        if not copy.is_file():
            problems.append(f"Falta {entry['path']}.")
            continue
        if _sha256(copy) != entry["sha256"]:
            problems.append(f"{entry['path']}: el contenido no coincide con el manifiesto.")
            continue
        with closing(sqlite3.connect(f"file:{copy.as_posix()}?mode=ro", uri=True)) as conn:
            try:
                result = conn.execute("PRAGMA integrity_check").fetchone()[0]
            except sqlite3.DatabaseError:
                result = "no es una base de datos SQLite"
        if result != "ok":
            problems.append(f"{entry['path']}: {result}.")
    return problems
