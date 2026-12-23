"""Trabajo síncrono (base de datos, disco, *hash*) desde una ruta ``async`` sin parar el bucle de eventos."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from starlette.concurrency import run_in_threadpool


async def run_blocking[**P, T](function: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
    """Ejecuta ``function`` en un hilo y espera su resultado, **también si cancelan la petición**.

    Un hilo no se puede cortar: con ``run_in_threadpool`` a secas, la cancelación seguiría adelante con el hilo aún
    usando la sesión de BD o el fichero que la limpieza va a cerrar. Aquí la cancelación llega cuando el hilo acaba.
    """
    work = asyncio.ensure_future(run_in_threadpool(function, *args, **kwargs))
    cancelled: asyncio.CancelledError | None = None
    while not work.done():
        try:
            await asyncio.wait({work})
        except asyncio.CancelledError as exc:
            cancelled = exc
    if cancelled is not None:
        if not work.cancelled():
            work.exception()  # consultada: asyncio no avisa de una excepción sin recoger
        raise cancelled
    return work.result()
