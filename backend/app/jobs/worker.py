"""Proceso worker (ADR-002): consume las colas de ``DOW_WORKER_QUEUES`` sobre la tabla ``runs``.

- Un subproceso ``multiprocessing`` *spawn* por job que recibe solo el ``run_id`` (``app.jobs.runner``). Este proceso
  **no importa doc_organize** (memoria): solo lo hacen los subprocesos.
- Latido de los runs y del propio worker; al arrancar cierra los runs huérfanos (latido caducado).
- Cancelación: el subproceso la atiende en un punto seguro; si no lo hace en ``DOW_CANCEL_GRACE_SECONDS`` se termina.
- Pasado ``DOW_JOB_TIMEOUT_SECONDS`` se pide una parada ordenada (como al cancelar, con ``cancel_reason=timeout``) para
  que la operación guarde lo hecho (la caché de un escaneo, G16); si no para en ``DOW_TIMEOUT_GRACE_SECONDS``, se
  termina. El run acaba ``failed``/``timeout`` en los dos casos.
- Un subproceso que sale con ``RECYCLE_EXIT`` (un escaneo largo que llegó a ``DOW_SCAN_RECYCLE_DOCUMENTS``, G38) se
  relanza para el **mismo run**, que sigue ``running``: el tiempo máximo cuenta desde el primer tramo.
- Tareas periódicas en un hilo aparte (con varios workers solo uno las hace): sondeo de ubicaciones, purga del
  workspace y publicación de las capacidades del contenedor. La copia de seguridad periódica (3.21.0) va en su propio
  hilo: puede tardar minutos y no debe retrasar a las demás.

Uso::

    python -m app.jobs.worker
"""

from __future__ import annotations

import logging
import multiprocessing
import os
import signal
import socket
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from multiprocessing.process import BaseProcess
from typing import Final

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from app import __version__
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db import backup
from app.db.models import (
    FINISHED_RUN_STATUSES,
    Artifact,
    DuplicateGroupRow,
    PeriodicTask,
    Run,
    RunEvent,
    Worker,
    utcnow,
)
from app.db.session import get_engine
from app.domain.backups import BACKUP_TASK
from app.domain.chat import service as chat_service
from app.domain.identity import users as identity_users
from app.domain.locations.service import probe_all
from app.domain.notifications import service as notifications
from app.domain.schedules import service as schedules
from app.domain.settings.service import effective_settings
from app.domain.uploads import service as uploads
from app.integrations.doc_organize import library_version, run_probe
from app.jobs import queue, runner
from app.jobs.context import RECYCLE_EXIT
from app.workspace import runs as workspace

logger = logging.getLogger(__name__)

POLL_SECONDS: Final = 1.0
MAINTENANCE_SECONDS: Final = 30.0
KILL_AFTER_TERMINATE: Final = 5.0
CAPABILITIES_EVERY: Final = timedelta(hours=1)
PURGE_EVERY: Final = timedelta(hours=1)
#: Purga de conversaciones del chat caducadas (``chat_retention_days``, fase 12).
CHAT_PURGE_EVERY: Final = timedelta(days=1)
SCHEDULES_EVERY: Final = timedelta(minutes=1)
NOTIFICATIONS_PURGE_EVERY: Final = timedelta(days=1)
UPLOADS_EXPIRE_EVERY: Final = timedelta(hours=1)
ORPHANS_EVERY: Final = timedelta(minutes=1)
STALE_WORKER_ROWS: Final = timedelta(days=1)
TIMEOUT_MESSAGE: Final = "La operación superó el tiempo máximo."
CRASHED: Final = ("failed", "crashed", "La operación terminó de forma inesperada.")
OUT_OF_MEMORY: Final = (
    "failed",
    "out_of_memory",
    "El worker se quedó sin memoria y el sistema terminó la operación (límite: {limit}). Un escaneo "
    "continúa donde se quedó al relanzarlo; si se repite, sube el límite o escanea las carpetas por separado.",
)
#: Variable de docker-compose que limita la memoria de cada worker: ``worker-gpu`` (cola ``gpu``) tiene la suya.
MEM_LIMIT_VAR: Final = "DOW_WORKER_MEM_LIMIT"
GPU_MEM_LIMIT_VAR: Final = "DOW_WORKER_GPU_MEM_LIMIT"
#: Código de salida de ``multiprocessing`` para un SIGKILL (``-signal.SIGKILL``; fijo: Windows no lo define).
SIGKILL_EXIT: Final = -9
#: Contador de procesos matados por falta de memoria en el cgroup del contenedor (v2, y v1 como alternativa).
OOM_EVENTS: Final = ("/sys/fs/cgroup/memory.events", "/sys/fs/cgroup/memory/memory.oom_control")


def oom_kills(paths: tuple[str, ...] = OOM_EVENTS) -> int | None:
    """``oom_kill`` del cgroup del contenedor, o ``None`` si no se puede leer (fuera de Linux o sin cgroup)."""
    for path in paths:
        try:
            with open(path, encoding="ascii") as handle:
                for line in handle:
                    key, _, value = line.partition(" ")
                    if key == "oom_kill":
                        return int(value)
        except OSError, ValueError:
            continue
    return None


#: Límite, pico y uso de memoria del contenedor (cgroup v2, y v1 como alternativa); ``max`` = sin límite.
CGROUP_MEMORY: Final[Mapping[str, tuple[str, ...]]] = {
    "memory_limit_bytes": ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"),
    "memory_peak_bytes": ("/sys/fs/cgroup/memory.peak", "/sys/fs/cgroup/memory/memory.max_usage_in_bytes"),
    "memory_current_bytes": ("/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory/memory.usage_in_bytes"),
}
#: Un ``memory.limit_in_bytes`` de cgroup v1 por encima de esto es «sin límite» (``PAGE_COUNTER_MAX``).
NO_LIMIT_V1: Final = 1 << 60


def _read_number(paths: tuple[str, ...]) -> int | None:
    for path in paths:
        try:
            with open(path, encoding="ascii") as handle:
                value = handle.read().strip()
        except OSError:
            continue
        if value == "max":
            return None
        try:
            number = int(value)
        except ValueError:
            continue
        return None if number >= NO_LIMIT_V1 else number
    return None


def resources(
    settings: Settings, memory: Mapping[str, tuple[str, ...]] = CGROUP_MEMORY
) -> dict[str, int | bool | None]:
    """Memoria del contenedor, OOM y tramos del escaneo (M3, Fase 10), para la ficha de workers del admin; desde la
    1.1.0 también los huecos de jobs (``slots``) y los ajustes del escaneo de este worker (G11)."""
    found: dict[str, int | bool | None] = {key: _read_number(paths) for key, paths in memory.items()}
    found["oom_kills"] = oom_kills()
    found["slots"] = settings.worker_concurrency
    found["scan_recycle_documents"] = settings.scan_recycle_documents
    found["scan_document_timeout_seconds"] = settings.scan_document_timeout_seconds
    found["scan_io_retries"] = settings.scan_io_retries
    found["scan_reuse_hashes"] = settings.scan_reuse_hashes
    return found


def crash_reason(
    exitcode: int | None,
    oom_before: int | None,
    oom_now: int | None,
    *,
    queues: Sequence[str] = ("cpu",),
) -> tuple[str, str, str]:
    """Por qué terminó un subproceso que no paró el worker: sin memoria si lo mató un SIGKILL ajeno y el contador
    de OOM del cgroup ha subido (o no se puede leer: un SIGKILL que no manda el worker casi siempre es el OOM).

    El mensaje de falta de memoria nombra la variable que limita a este worker según sus ``queues`` (hotfix 1.4.2).
    """
    killed = exitcode == SIGKILL_EXIT
    oom = oom_before is None or oom_now is None or oom_now > oom_before
    if not (killed and oom):
        return CRASHED
    status, code, template = OUT_OF_MEMORY
    return status, code, template.format(limit=GPU_MEM_LIMIT_VAR if "gpu" in queues else MEM_LIMIT_VAR)


@dataclass
class Slot:
    """Job en marcha en un subproceso."""

    run_id: str
    process: BaseProcess
    started: float = field(default_factory=time.monotonic)
    cancel_seen: float | None = None
    timeout_seen: float | None = None
    stop_reason: tuple[str, str | None, str | None] | None = None
    oom_kills_at_start: int | None = field(default_factory=oom_kills)
    segment: int = 1


class JobWorker:
    """Bucle principal del worker."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.id = f"{socket.gethostname()}:{os.getpid()}"
        self.queues = settings.queues
        self.factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
        self.slots: dict[str, Slot] = {}
        self.mp = multiprocessing.get_context("spawn")
        self._last_heartbeat = 0.0
        self._capabilities_running = threading.Lock()
        self._backup_running = threading.Lock()

    # --- ciclo de vida -----------------------------------------------------------------------------------------

    def register(self) -> None:
        """Da de alta el worker y cierra los runs huérfanos de una caída anterior."""
        with self.factory() as db:
            db.merge(
                Worker(
                    id=self.id,
                    queues=list(self.queues),
                    version=__version__,
                    doc_organize_version=library_version(),
                    started_at=utcnow(),
                    heartbeat_at=utcnow(),
                )
            )
            db.commit()
            orphans = queue.close_orphans(db, stale_before=self._stale_before(), worker_id=self.id)
        if orphans:
            logger.warning("Runs huérfanos cerrados", extra={"count": len(orphans)})
        logger.info("Worker iniciado", extra={"worker_id": self.id, "queues": list(self.queues)})

    def _stale_before(self) -> datetime:
        return utcnow() - timedelta(seconds=3 * self.settings.worker_heartbeat_seconds)

    def serve(self, stop: threading.Event) -> None:
        """Atiende las colas hasta que ``stop`` se active."""
        self.register()
        with self.factory() as db:
            identity_users.warn_if_no_instance_admin(db)  # F0 (2.7): solo avisa
        threading.Thread(target=self._maintenance, args=(stop,), name="dow-maintenance", daemon=True).start()
        self.refresh_capabilities()
        while not stop.is_set():
            self.tick()
            stop.wait(POLL_SECONDS)
        self.shutdown()

    def shutdown(self) -> None:
        """Termina los subprocesos en marcha (sus runs quedan ``failed``/``interrupted``) y se da de baja."""
        for slot in list(self.slots.values()):
            if slot.process.is_alive():
                slot.process.terminate()
                slot.process.join(KILL_AFTER_TERMINATE)
                if slot.process.is_alive():
                    slot.process.kill()
                    slot.process.join()
            with self.factory() as db:
                queue.finish(db, slot.run_id, "failed", code="interrupted", message="El worker se detuvo.")
        self.slots.clear()
        with self.factory() as db:
            db.execute(delete(Worker).where(Worker.id == self.id))
            db.commit()
        logger.info("Worker detenido", extra={"worker_id": self.id})

    # --- bucle -------------------------------------------------------------------------------------------------

    def tick(self) -> None:
        """Una vuelta: recoge terminados, vigila cancelaciones y timeouts, late y reclama trabajo nuevo."""
        self._reap()
        self._supervise()
        now = time.monotonic()
        if now - self._last_heartbeat >= self.settings.worker_heartbeat_seconds:
            self._heartbeat()
            self._last_heartbeat = now
        while len(self.slots) < self.settings.worker_concurrency:
            with self.factory() as db:
                run_id = queue.claim_next(db, self.id, self.queues)
            if run_id is None:
                break
            self._start(run_id)

    def _start(self, run_id: str, previous: Slot | None = None) -> None:
        process = self.mp.Process(target=runner.main, args=(run_id,), name=f"dow-run-{run_id[:8]}")
        try:
            process.start()
        except OSError as exc:
            logger.error("No se pudo lanzar el subproceso", extra={"run_id": run_id, "exc_type": type(exc).__name__})
            with self.factory() as db:
                queue.finish(db, run_id, "failed", code="spawn_failed", message="No se pudo iniciar la operación.")
            return
        slot = Slot(run_id=run_id, process=process)
        if previous is not None:  # mismo run: el timeout y la cancelación siguen contando desde el primer tramo
            slot.started, slot.timeout_seen, slot.cancel_seen = previous.started, previous.timeout_seen, None
            slot.segment = previous.segment + 1
        self.slots[run_id] = slot
        logger.info("Run lanzado", extra={"run_id": run_id, "pid": process.pid, "segment": slot.segment})

    def _recycle(self, slot: Slot) -> tuple[str, str | None, str | None] | None:
        """Relanza el run de un subproceso que salió con ``RECYCLE_EXIT`` (``None``) o, si entretanto se pidió parar,
        devuelve cómo cerrarlo: lo hecho ya está guardado en el run y en la caché."""
        with self.factory() as db:
            row = db.execute(
                select(Run.status, Run.cancel_requested, Run.cancel_reason).where(Run.id == slot.run_id)
            ).one_or_none()
        if row is None or row.status != "running":
            return CRASHED
        if row.cancel_requested:
            return (
                ("failed", "timeout", TIMEOUT_MESSAGE) if row.cancel_reason == "timeout" else ("cancelled", None, None)
            )
        self._start(slot.run_id, previous=slot)
        return None

    def _reap(self) -> None:
        for run_id, slot in list(self.slots.items()):
            if slot.process.is_alive():
                continue
            slot.process.join()
            del self.slots[run_id]
            if slot.stop_reason is None and slot.process.exitcode == RECYCLE_EXIT:
                closing = self._recycle(slot)
                if closing is None:
                    continue
                status, code, message = closing
            else:
                status, code, message = slot.stop_reason or crash_reason(
                    slot.process.exitcode, slot.oom_kills_at_start, oom_kills(), queues=self.queues
                )
            with self.factory() as db:
                # Si el subproceso cerró el run él mismo, ``finish`` no hace nada.
                if queue.finish(db, run_id, status, code=code, message=message):
                    logger.warning(
                        "Run cerrado por el worker",
                        extra={"run_id": run_id, "status": status, "exitcode": slot.process.exitcode},
                    )
                    register_log(db, self.settings, run_id)

    def _supervise(self) -> None:
        if not self.slots:
            return
        now = time.monotonic()
        with self.factory() as db:
            requested = queue.cancel_requested(db, list(self.slots))
        for run_id, slot in self.slots.items():
            if slot.stop_reason:
                if now - slot.started > 0 and slot.process.is_alive():
                    slot.process.kill()
                continue
            if slot.timeout_seen is not None:
                if now - slot.timeout_seen > self.settings.timeout_grace_seconds:
                    self._stop(slot, ("failed", "timeout", TIMEOUT_MESSAGE))
            elif now - slot.started > self.settings.job_timeout_seconds:
                slot.timeout_seen = now
                with self.factory() as db:
                    queue.request_stop(db, run_id, reason="timeout")
                logger.warning("Run fuera de tiempo: parada ordenada pedida", extra={"run_id": run_id})
            elif run_id in requested:
                slot.cancel_seen = slot.cancel_seen or now
                if now - slot.cancel_seen > self.settings.cancel_grace_seconds:
                    self._stop(slot, ("cancelled", "cancel_forced", None))

    def _stop(self, slot: Slot, reason: tuple[str, str | None, str | None]) -> None:
        slot.stop_reason = reason
        slot.started = time.monotonic() + KILL_AFTER_TERMINATE  # plazo para ``kill`` si ignora ``terminate``
        slot.process.terminate()
        logger.warning("Subproceso terminado", extra={"run_id": slot.run_id, "reason": reason[1]})

    def _heartbeat(self) -> None:
        with self.factory() as db:
            queue.heartbeat(db, list(self.slots))
            worker = db.get(Worker, self.id)
            if worker is None:  # p. ej. borrado a mano: se vuelve a registrar
                db.merge(Worker(id=self.id, queues=list(self.queues), version=__version__, started_at=utcnow()))
                db.commit()
                return
            worker.heartbeat_at = utcnow()
            worker.resources = resources(self.settings)
            refresh = worker.refresh_requested
            worker.refresh_requested = False
            db.commit()
        if refresh:
            self.refresh_capabilities()

    # --- tareas en segundo plano -------------------------------------------------------------------------------

    def refresh_capabilities(self) -> None:
        """Sondea las capacidades del contenedor en un hilo (subproceso con torch) y las publica."""
        if not self._capabilities_running.acquire(blocking=False):
            return

        def _run() -> None:
            try:
                capabilities = asdict(run_probe())
            except RuntimeError as exc:
                logger.warning("Sondeo de capacidades fallido", extra={"exc_type": type(exc).__name__})
                return
            finally:
                self._capabilities_running.release()
            with self.factory() as db:
                db.execute(
                    update(Worker)
                    .where(Worker.id == self.id)
                    .values(capabilities=capabilities, capabilities_at=utcnow())
                )
                db.commit()

        threading.Thread(target=_run, name="dow-capabilities", daemon=True).start()

    def _maintenance(self, stop: threading.Event) -> None:
        while not stop.wait(MAINTENANCE_SECONDS):
            try:
                self.maintenance_once()
            except Exception as exc:  # noqa: BLE001 - el hilo no debe morir por un fallo puntual
                logger.error("Tarea periódica fallida", extra={"exc_type": type(exc).__name__})

    def maintenance_once(self) -> None:
        """Sondeo de ubicaciones, escaneos programados, purgas, capacidades y limpieza de workers caídos, si les toca."""
        with self.factory() as db:
            settings = effective_settings(db, self.settings)
            interval = settings.location_probe_interval_minutes
            if interval and queue.claim_periodic(db, "probe_locations", self.id, timedelta(minutes=interval)):
                logger.info("Ubicaciones sondeadas", extra={"statuses": probe_all(db, settings)})
            self._start_backup(db, settings)
            if queue.claim_periodic(db, "purge_workspace", self.id, PURGE_EVERY):
                purge_workspace(db, settings)
            if settings.chat_retention_days and queue.claim_periodic(db, "purge_chat", self.id, CHAT_PURGE_EVERY):
                chat_service.purge_expired(db, settings)
            if queue.claim_periodic(db, "scan_schedules", self.id, SCHEDULES_EVERY):
                fired = schedules.fire_due(db, settings)
                if fired:
                    logger.info("Escaneos programados", extra={"outcomes": fired})
            if queue.claim_periodic(db, "expire_uploads", self.id, UPLOADS_EXPIRE_EVERY):
                uploads.expire_quarantine(db, settings)
            if queue.claim_periodic(db, "purge_notifications", self.id, NOTIFICATIONS_PURGE_EVERY):
                notifications.purge_read(db, retention_days=settings.notification_retention_days)
            if queue.claim_periodic(db, "close_orphans", self.id, ORPHANS_EVERY):
                # Runs de workers que murieron sin que nadie los reiniciara (varios workers, o uno que no vuelve).
                for run_id in queue.close_orphans(db, stale_before=self._stale_before()):
                    logger.warning("Run huérfano cerrado", extra={"run_id": run_id})
            if queue.claim_periodic(db, f"capabilities:{self.id}", self.id, CAPABILITIES_EVERY):
                self.refresh_capabilities()
            gone = list(db.scalars(select(Worker.id).where(Worker.heartbeat_at < utcnow() - STALE_WORKER_ROWS)))
            if gone:
                db.execute(delete(Worker).where(Worker.id.in_(gone)))
                db.execute(delete(PeriodicTask).where(PeriodicTask.name.in_([f"capabilities:{w}" for w in gone])))
            db.commit()

    def _start_backup(self, db: Session, settings: Settings) -> threading.Thread | None:
        """Lanza la copia de seguridad periódica en su hilo si está activada y le toca; ``None`` si no."""
        hours = settings.backup_interval_hours
        if not hours or not self._backup_running.acquire(blocking=False):
            return None
        started = False
        try:
            if not queue.claim_periodic(db, BACKUP_TASK, self.id, timedelta(hours=hours)):
                return None
            thread = threading.Thread(target=self._backup, args=(settings,), name="dow-backup", daemon=True)
            thread.start()
            started = True
            return thread
        finally:
            if not started:
                self._backup_running.release()

    def _backup(self, settings: Settings) -> None:
        try:
            began = time.monotonic()
            try:
                target = backup.periodic_backup(settings, keep=settings.backup_keep)
            except backup.BackupFailedError as exc:
                logger.error(
                    "Copia de seguridad fallida",
                    extra={"code": exc.code, "exc_type": type(exc.__cause__).__name__ if exc.__cause__ else None},
                )
                with self.factory() as db:
                    notifications.notify_backup_failed(db, exc.code)
                return
            logger.info(
                "Copia de seguridad hecha", extra={"backup": target.name, "seconds": round(time.monotonic() - began, 1)}
            )
        except Exception as exc:  # noqa: BLE001 - un fallo al avisar no debe perderse sin registro
            logger.error("Copia de seguridad fallida", extra={"exc_type": type(exc).__name__})
        finally:
            self._backup_running.release()


def register_log(db: Session, settings: Settings, run_id: str) -> None:
    """Registra ``logs/run.log`` como artefacto si el subproceso no llegó a hacerlo (timeout, *kill*, caída)."""
    if db.scalar(select(Artifact.id).where(Artifact.run_id == run_id, Artifact.kind == "log")) is not None:
        return
    path = workspace.artifact_path(settings, run_id, workspace.LOG_REL)
    if path is None:
        return
    created_by = db.scalar(select(Run.created_by).where(Run.id == run_id))
    db.add(
        Artifact(
            run_id=run_id,
            name="run.log",
            kind="log",
            rel_path=workspace.LOG_REL,
            size_bytes=path.stat().st_size,
            content_type="text/plain",
            created_by=created_by,
        )
    )
    db.commit()


def purge_workspace(db: Session, settings: Settings) -> int:
    """Borra las carpetas de runs terminados hace más de ``run_retention_days``, sus eventos de progreso y avisos y los
    grupos de duplicados de sus vistas previas.

    Se conservan la fila del run (historial), sus artefactos (para responder 410) y sus eventos de estado.
    """
    limit = utcnow() - timedelta(days=settings.run_retention_days)
    expired = list(
        db.scalars(
            select(Run.id).where(
                Run.status.in_(FINISHED_RUN_STATUSES), Run.finished_at < limit, Run.workspace_purged_at.is_(None)
            )
        )
    )
    for run_id in expired:
        workspace.purge(settings, run_id)
        db.execute(update(Run).where(Run.id == run_id).values(workspace_purged_at=utcnow()))
        db.execute(delete(RunEvent).where(RunEvent.run_id == run_id, RunEvent.type.in_(("progress", "log"))))
        db.execute(delete(DuplicateGroupRow).where(DuplicateGroupRow.run_id == run_id))
        db.commit()
    if expired:
        logger.info("Workspace purgado", extra={"runs": len(expired)})
    return len(expired)


def main() -> int:
    settings = get_settings()
    configure_logging(settings.log_level)
    stop = threading.Event()

    def _handle(signum: int, _: object) -> None:
        logger.info("Señal recibida", extra={"signal": signal.Signals(signum).name})
        stop.set()

    signal.signal(signal.SIGTERM, _handle)
    signal.signal(signal.SIGINT, _handle)
    JobWorker(settings).serve(stop)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
