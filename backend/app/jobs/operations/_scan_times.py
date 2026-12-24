"""Tiempo de cada documento de un escaneo (3.21.0): un CSV descargable y un resumen en los avisos del run.

Sirve para elegir ``DOW_SCAN_DOCUMENT_TIMEOUT_SECONDS`` con datos del propio corpus. El CSV se escribe carpeta a carpeta y
tramo a tramo (la carpeta del run es la misma en todos), así que no hay nada que guardar entre tramos.
"""

from __future__ import annotations

import csv
import math
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Final

from app.integrations.doc_organize import ScanTiming
from app.jobs.context import JobContext

TIMES_REL: Final = "outputs/tiempos_por_documento.csv"
HEADER: Final = ("documento", "pasada", "segundos", "convertido")
#: Comienzos que una hoja de cálculo tomaría por una fórmula: el nombre de un fichero no debe ejecutar nada.
_FORMULA: Final = ("=", "+", "-", "@", "\t", "\r")


def percentile(ordered: Sequence[float], fraction: float) -> float:
    """Percentil por rango más próximo de una lista ordenada y no vacía: siempre un valor medido.

    Example:
        >>> percentile([1.0, 2.0, 3.0, 40.0], 0.5), percentile([1.0, 2.0, 3.0, 40.0], 0.95)
        (2.0, 40.0)
    """
    return ordered[max(0, math.ceil(len(ordered) * fraction) - 1)]


def save_times(ctx: JobContext, timings: Sequence[ScanTiming], relative: Callable[[str], str]) -> None:
    """Añade ``timings`` al CSV del run, con las rutas que da ``relative`` (sin las del contenedor)."""
    if not timings:
        return
    path = ctx.workdir / TIMES_REL
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        new = not path.exists()
        # Con BOM y «;»: es como lo abre bien una hoja de cálculo en español.
        with path.open("a", encoding="utf-8-sig" if new else "utf-8", newline="") as handle:
            writer = csv.writer(handle, delimiter=";")
            if new:
                writer.writerow(HEADER)
            for timing in timings:
                name = relative(timing.path)
                writer.writerow(
                    (
                        f"'{name}" if name.startswith(_FORMULA) else name,
                        timing.phase,
                        f"{timing.seconds:.2f}",
                        "sí" if timing.success else "no",
                    )
                )
    except OSError:  # es una medida: no estropea un escaneo que va bien
        ctx.log("No se pudieron guardar los tiempos por documento.", level="warning")


def report_times(ctx: JobContext) -> None:
    """Registra el CSV como fichero del run y resume los tiempos en un aviso; nada si no se convirtió ningún documento."""
    path: Path = ctx.workdir / TIMES_REL
    if not path.is_file():
        return
    try:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            seconds = sorted(float(row["segundos"]) for row in csv.DictReader(handle, delimiter=";"))
    except OSError, ValueError, KeyError, TypeError:  # p. ej. una línea a medias de un tramo que se cortó
        seconds = []
    ctx.add_artifact(TIMES_REL)
    if seconds:
        values = [f"{percentile(seconds, fraction):.1f}" for fraction in (0.5, 0.95, 0.99, 1)]
        ctx.log(
            f"Segundos por documento y pasada: mediana {values[0]}, percentil 95 {values[1]}, percentil 99 {values[2]}, "
            f"máximo {values[3]} ({len(seconds)} medidas)."
        )
