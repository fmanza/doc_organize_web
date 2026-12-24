"""Partes de un resumen o de un análisis: una llamada al modelo por parte, en serie o varias a la vez.

En serie (``chat_ai_parallel_calls`` = 1, por defecto) cada parte usa el estado del turno. En paralelo, cada una usa
un estado propio que se suma al del turno cuando le toca, y siempre:

- el resultado se entrega **en el orden de las partes**, no en el que acaban;
- las llamadas se **reservan antes de lanzar** (:data:`RESERVED_CALLS`) de un total común, y ninguna petición sale sin
  reserva: los reintentos de la librería también la piden;
- el borrador se publica en orden (:class:`_OrderedDraft`).

Quien crea las partes reparte antes los identificadores de fuente (``S1``, ``S2``…): dos partes nunca comparten uno.
"""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from typing import Final

from app.integrations.doc_organize import answer as library
from app.jobs.context import JobCancelled
from app.jobs.operations.chat.generate import _Checked
from app.jobs.operations.chat.state import _CallPool, _OutOfCalls, _State

#: Llamadas que se apartan por parte antes de lanzarla: generar y el reintento de validación. Lo no usado se devuelve.
RESERVED_CALLS: Final = 2

DraftWriter = Callable[[list[str]], None]


class _OrderedDraft:
    """Borrador de un resumen por partes: lo ya validado de las partes anteriores seguido de lo que lleva escrito la
    primera sin terminar. Lo que escriben las siguientes se guarda y no se ve hasta que les toca. Si pasa del tope,
    las últimas afirmaciones."""

    def __init__(self, writer: DraftWriter) -> None:
        self._writer = writer
        self._lock = threading.Lock()
        self._written: list[str] = []
        self._pending: dict[int, list[str]] = {}
        self._current = 0

    def part(self, index: int) -> DraftWriter:
        """Dónde escribe la parte ``index`` (desde 0, sin huecos)."""

        def _write(claims: list[str]) -> None:
            with self._lock:
                self._pending[index] = claims
                if index == self._current:
                    self._publish()

        return _write

    def finish(self, index: int, claims: Iterable[str]) -> None:
        """La parte ``index`` acabó con estas afirmaciones ya validadas (se llama en orden)."""
        with self._lock:
            self._written.extend(text[: library.MAX_DRAFT_CHARS] for text in claims)
            self._pending.pop(index, None)
            self._current = index + 1
            if self._current in self._pending:
                self._publish()

    def _publish(self) -> None:
        self._writer([*self._written, *self._pending[self._current]][-library.MAX_DRAFT_CLAIMS :])


def _run_parts[Part](
    state: _State, parts: Iterable[Part], work: Callable[[_State, Part], _Checked], *, parallel: int
) -> Iterator[tuple[Part, _Checked | None]]:
    """``work`` de cada parte, con ``parallel`` a la vez como mucho, en el orden de ``parts``. ``None`` = a esa parte
    no le quedaron llamadas o tiempo; después no se lanza ninguna más (las ya lanzadas terminan y se entregan).

    Raises:
        JobCancelled: Se pidió cancelar (con el uso de todas las partes lanzadas).
        _TurnFailed: Falló una parte. No se lanzan más y se espera a las que están en marcha, para contar su uso.
    """
    if parallel > 1:
        try:
            yield from _in_parallel(state, parts, work, parallel)
        except JobCancelled:
            raise JobCancelled(state.result(turn_status="cancelled")) from None
        return
    for part in parts:
        try:
            checked = work(state, part)
        except _OutOfCalls:
            yield part, None
            return
        yield part, checked


def _in_parallel[Part](
    state: _State, parts: Iterable[Part], work: Callable[[_State, Part], _Checked], parallel: int
) -> Iterator[tuple[Part, _Checked | None]]:
    pool = _CallPool(state.calls_left())
    stop = threading.Event()

    def _run(own: _State, part: Part) -> _Checked:
        try:
            return work(own, part)
        finally:
            pool.give(own.max_calls - own.calls)

    source = iter(parts)
    launching = True
    waiting: list[Part] = []  # la siguiente parte, a la espera de llamadas (una como mucho)
    launched: deque[tuple[Part, _State, Future[_Checked]]] = deque()
    executor = ThreadPoolExecutor(max_workers=parallel, thread_name_prefix="dow-chat-part")
    try:
        while True:
            while launching and sum(not future.done() for _, _, future in launched) < parallel:
                if not waiting:
                    waiting.extend(part for part in (next(source, None),) if part is not None)
                    if not waiting:
                        launching = False
                        break
                reserved = pool.take(RESERVED_CALLS)
                if not reserved:
                    break
                part = waiting.pop()
                own = state.for_part(reserved, pool, stop)
                launched.append((part, own, executor.submit(_run, own, part)))
            if not launched:
                if waiting:
                    yield waiting.pop(), None
                return
            if not launched[0][2].done():
                wait([future for _, _, future in launched if not future.done()], return_when=FIRST_COMPLETED)
                continue
            part, own, future = launched.popleft()
            state.absorb(own)
            try:
                checked = future.result()
            except _OutOfCalls:
                launching = False
                waiting.clear()
                yield part, None
                continue
            yield part, checked
    finally:
        stop.set()
        executor.shutdown(wait=True, cancel_futures=True)
        for _, own, _ in launched:
            state.absorb(own)
