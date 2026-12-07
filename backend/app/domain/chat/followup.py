"""Un turno con IA sigue a su run (fase 13, §15): si el run se cierra sin que la operación haya cerrado el turno, el
turno toma un estado final coherente.

- Run ``cancelled`` (en cola o en marcha) → turno ``cancelled``.
- Run ``failed`` por caída, reinicio o parada del worker (``orphaned``, ``interrupted``, ``crashed``,
  ``out_of_memory``, ``spawn_failed``) → turno ``interrupted``: nunca se presenta como final.
- Cualquier otro cierre (``timeout``, error interno…) → turno ``error`` con el código.

Solo toca turnos aún ``queued`` o ``running``: si la operación ya guardó su estado final, no cambia nada. No confirma:
quien llama lo hace en la misma transacción que el cierre del run (``queue.finish``, ``runs.service.cancel``).
"""

from __future__ import annotations

from typing import Final

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.db.models import CHAT_ACTIVE_TURN_STATUSES, ChatTurn

#: Códigos de cierre del worker que significan «se cortó», no «falló la respuesta».
INTERRUPTED_CODES: Final = frozenset({"orphaned", "interrupted", "crashed", "out_of_memory", "spawn_failed"})


def turn_status_for(run_status: str, code: str | None) -> str:
    """Estado final del turno para un run cerrado con ``run_status`` y ``code``.

    >>> turn_status_for("cancelled", None), turn_status_for("failed", "orphaned"), turn_status_for("failed", "timeout")
    ('cancelled', 'interrupted', 'error')
    """
    if run_status == "cancelled":
        return "cancelled"
    if run_status == "failed" and code in INTERRUPTED_CODES:
        return "interrupted"
    return "error"


def follow_run(db: Session, run_id: str, run_status: str, code: str | None) -> int:
    """Cierra los turnos aún activos del run ``run_id``; devuelve cuántos. No confirma."""
    status = turn_status_for(run_status, code)
    result: dict[str, object] = {} if status == "cancelled" else {"error_code": code or "internal"}
    closed = db.execute(
        update(ChatTurn)
        .where(ChatTurn.run_id == run_id, ChatTurn.status.in_(CHAT_ACTIVE_TURN_STATUSES))
        .values(status=status, result=result, draft=None)
    )
    return int(getattr(closed, "rowcount", 0) or 0)
