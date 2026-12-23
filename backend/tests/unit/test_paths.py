"""Resolvedor de rutas (ADR-007): sintaxis, escape por enlaces simbólicos, oráculo de existencia y timeouts."""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.domain.locations import paths
from app.domain.locations.errors import FolderNotFoundError, InvalidRelativePathError, LocationUnavailableError
from app.domain.locations.paths import (
    MAX_CALLS_PER_ROOT,
    list_subfolders,
    normalize_relative,
    parent_of,
    resolve_within,
    run_with_timeout,
)


def _can_symlink(tmp_path: Path) -> bool:
    try:
        (tmp_path / "_probe_link").symlink_to(tmp_path, target_is_directory=True)
    except OSError, NotImplementedError:
        return False
    (tmp_path / "_probe_link").unlink()
    return True


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """``root/{a/b, c}`` con un fichero en la raíz y una carpeta hermana fuera de la raíz."""
    root = tmp_path / "root"
    (root / "a" / "b").mkdir(parents=True)
    (root / "c").mkdir()
    (root / "fichero.txt").write_text("x", encoding="utf-8")
    (tmp_path / "fuera" / "secreta").mkdir(parents=True)
    return root


@pytest.mark.parametrize(
    ("raw", "expected"), [(None, ""), ("", ""), (".", ""), ("a/b", "a/b"), ("a//b/", "a/b"), ("./a/./b", "a/b")]
)
def test_normalize_accepts_relative_paths(raw: str | None, expected: str) -> None:
    assert normalize_relative(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "/etc",
        "//nas.example.internal/share",
        "\\\\nas\\share",
        "C:\\Windows",
        "c:/x",
        "a\\b",
        "../fuera",
        "a/../../x",
        "a\x00b",
    ],
)
def test_normalize_rejects_absolute_unc_drive_backslash_dotdot_and_nul(raw: str) -> None:
    with pytest.raises(InvalidRelativePathError):
        normalize_relative(raw)


def test_resolve_inside_root(tree: Path) -> None:
    resolved = resolve_within(tree, "a/b", timeout=5)

    assert resolved.relative == "a/b"
    assert resolved.absolute == (tree / "a" / "b").resolve()
    assert resolve_within(tree, "", timeout=5).relative == ""


@pytest.mark.parametrize("raw", ["no-existe", "a/no-existe", "fichero.txt"])
def test_missing_or_not_a_folder_is_not_found(tree: Path, raw: str) -> None:
    with pytest.raises(FolderNotFoundError):
        resolve_within(tree, raw, timeout=5)


def test_symlink_escaping_root_is_not_found_like_a_missing_folder(tree: Path, tmp_path: Path) -> None:
    if not _can_symlink(tmp_path):
        pytest.skip("Sin permiso para crear enlaces simbólicos (Windows sin modo desarrollador)")
    (tree / "salida").symlink_to(tmp_path / "fuera", target_is_directory=True)

    with pytest.raises(FolderNotFoundError) as escaped:
        resolve_within(tree, "salida/secreta", timeout=5)
    with pytest.raises(FolderNotFoundError) as missing:
        resolve_within(tree, "salida/no-existe", timeout=5)

    assert (escaped.value.status, escaped.value.detail) == (missing.value.status, missing.value.detail)


def test_symlink_inside_root_is_followed(tree: Path, tmp_path: Path) -> None:
    if not _can_symlink(tmp_path):
        pytest.skip("Sin permiso para crear enlaces simbólicos (Windows sin modo desarrollador)")
    (tree / "atajo").symlink_to(tree / "a", target_is_directory=True)

    assert resolve_within(tree, "atajo/b", timeout=5).relative == "a/b"


def test_missing_root_is_unavailable(tmp_path: Path) -> None:
    with pytest.raises(LocationUnavailableError):
        resolve_within(tmp_path / "desmontada", "", timeout=5)


def test_list_subfolders_sorted_without_files_or_escaping_links(tree: Path, tmp_path: Path) -> None:
    (tree / "B-mayúscula").mkdir()
    if _can_symlink(tmp_path):
        (tree / "salida").symlink_to(tmp_path / "fuera", target_is_directory=True)

    names = list_subfolders(resolve_within(tree, "", timeout=5), timeout=5)

    assert names == ["a", "B-mayúscula", "c"]


def test_slow_io_becomes_unavailable(tmp_path: Path) -> None:
    start = time.monotonic()
    with pytest.raises(LocationUnavailableError):
        run_with_timeout(lambda: time.sleep(2), timeout=0.1, root=tmp_path)

    assert time.monotonic() - start < 1.5


@pytest.fixture
def hang() -> Iterator[threading.Event]:
    """Una E/S que no vuelve hasta que se activa el evento (montaje colgado)."""
    event = threading.Event()
    yield event
    event.set()


def _hang_all(root: Path, event: threading.Event) -> None:
    with ThreadPoolExecutor(MAX_CALLS_PER_ROOT) as pool:
        calls = [pool.submit(run_with_timeout, event.wait, 0.1, root=root) for _ in range(MAX_CALLS_PER_ROOT)]
        for call in calls:
            with pytest.raises(LocationUnavailableError):
                call.result()


def _wait_until_idle(root: Path) -> None:
    deadline = time.monotonic() + 5
    while paths._calls[root].stuck and time.monotonic() < deadline:
        time.sleep(0.01)
    assert paths._calls[root].stuck == 0


def test_hung_locations_do_not_affect_the_others(tree: Path, tmp_path: Path, hang: threading.Event) -> None:
    """Tres ubicaciones colgadas (más llamadas que los 8 hilos comunes de antes) y otra que responde (web 3.18.8)."""
    for name in ("nas-1", "nas-2", "nas-3"):
        _hang_all(tmp_path / name, hang)

    assert resolve_within(tree, "a", timeout=2).relative == "a"
    assert list_subfolders(resolve_within(tree, "", timeout=2), timeout=2) == ["a", "c"]


def test_hung_location_fails_at_once_and_recovers(tmp_path: Path, hang: threading.Event) -> None:
    root = tmp_path / "nas"
    _hang_all(root, hang)

    start = time.monotonic()
    with pytest.raises(LocationUnavailableError):
        run_with_timeout(lambda: "ok", timeout=5, root=root)
    assert time.monotonic() - start < 1

    hang.set()
    _wait_until_idle(root)
    assert run_with_timeout(lambda: "ok", timeout=5, root=root) == "ok"


def test_busy_location_waits_for_its_turn(tmp_path: Path) -> None:
    """Más llamadas a la vez que huecos, pero vivas: esperan su turno y ninguna falla."""

    def _work(number: int) -> int:
        time.sleep(0.05)
        return number

    count = MAX_CALLS_PER_ROOT * 4
    with ThreadPoolExecutor(count) as pool:
        calls = [pool.submit(run_with_timeout, lambda n=n: _work(n), 10, root=tmp_path) for n in range(count)]
        assert [call.result() for call in calls] == list(range(count))


def test_turns_are_first_come_first_served() -> None:
    calls = paths._RootCalls(free=0)
    order: list[int] = []

    def _wait(number: int) -> None:
        assert calls.acquire(5)
        order.append(number)
        with paths._calls_lock:
            calls.release()

    with ThreadPoolExecutor(5) as pool:
        for number in range(5):
            pool.submit(_wait, number)
            while len(calls.waiting) <= number:
                time.sleep(0.001)
        with paths._calls_lock:
            calls.release()

    assert order == list(range(5))
    assert (calls.free, len(calls.waiting)) == (1, 0)


def test_expired_turn_leaves_the_queue() -> None:
    calls = paths._RootCalls(free=0)

    assert not calls.acquire(0.01)

    with paths._calls_lock:
        calls.release()
    assert (calls.free, len(calls.waiting)) == (1, 0)


def test_call_that_never_got_a_thread_does_not_run_later(
    tmp_path: Path, hang: threading.Event, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sin hilos libres en total, la llamada caduca y no se ejecuta después (podría ser una escritura)."""
    ran: list[bool] = []
    with ThreadPoolExecutor(1) as pool:
        monkeypatch.setattr(paths, "_IO_POOL", pool)
        with pytest.raises(LocationUnavailableError):
            run_with_timeout(hang.wait, 0.05, root=tmp_path / "nas")
        with pytest.raises(LocationUnavailableError):
            run_with_timeout(lambda: ran.append(True), 0.05, root=tmp_path / "otra")
        hang.set()

    assert ran == []
    assert paths._calls[tmp_path / "otra"].stuck == 0


@pytest.mark.parametrize("error", [PermissionError("no"), TimeoutError("el servidor no responde")])
def test_failed_calls_free_their_slot(tmp_path: Path, error: OSError) -> None:
    def _fail() -> None:
        raise error

    for _ in range(MAX_CALLS_PER_ROOT * 2):
        with pytest.raises((PermissionError, LocationUnavailableError)):
            run_with_timeout(_fail, 5, root=tmp_path)

    assert run_with_timeout(lambda: "ok", 5, root=tmp_path) == "ok"


@pytest.mark.parametrize(("relative", "parent"), [("", None), ("a", ""), ("a/b/c", "a/b")])
def test_parent_of(relative: str, parent: str | None) -> None:
    assert parent_of(relative) == parent


def test_unreadable_folder_is_unavailable(tree: Path) -> None:
    if os.name == "nt" or os.geteuid() == 0:
        pytest.skip("Los permisos POSIX no aplican en Windows ni como root")
    locked = tree / "a"
    locked.chmod(0)
    try:
        with pytest.raises(LocationUnavailableError):
            list_subfolders(resolve_within(tree, "a", timeout=5), timeout=5)
    finally:
        locked.chmod(0o755)
