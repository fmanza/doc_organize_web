"""Etiquetado y medición del análisis exhaustivo (F3).

Trabaja sobre un libro (``build/private/etiquetado_analisis.xlsx``) con dos hojas:

- «Peticiones»: ``id``, ``petición``, ``todo el ámbito`` (sí/no) y notas. Las escribe una persona **antes** de ver
  ningún candidato.
- «Pasajes»: por petición, los pasajes candidatos con su documento, sección, fragmento y una columna «elemento» que
  marca la persona: ``sí`` (el pasaje contiene al menos un elemento de lo pedido), ``no`` o vacío (sin revisar).

``candidates``
    Construye el índice de ``--conversion`` en una carpeta temporal local y, por petición, rellena «Pasajes» con los
    pasajes de alta cobertura (cualquier término de la petición, hasta ``--per-request``), en el ámbito de
    ``--context-documents`` si se da. Si se vuelve a ejecutar, conserva las marcas de las filas que siguen.

``measure``
    Ejecuta el análisis de cada petición con el camino del job (``chat.documents._analyze``) contra el LiteLLM de las variables
    de doc_organize, y compara lo citado con lo marcado:

    - **cobertura**: pasajes marcados ``sí`` citados por algún elemento (o una copia con el mismo texto) / marcados;
    - **precisión**: elementos que citan algún pasaje marcado ``sí`` / elementos que citan algún pasaje revisado;
    - llamadas, tokens, documentos recorridos, duración y citas inválidas publicadas.

    La puerta (PLAN de F3, fijada antes de medir): cobertura media ≥ 0,90, precisión ≥ 0,80, 0 citas inválidas, dentro
    de ``chat_analysis_max_calls``, en ámbitos de hasta 60 documentos.

**Privacidad**: el libro vive en ``build/private`` (fuera de git). Los informes solo llevan cifras; por consola solo
salen recuentos.

Uso (desde ``backend/``)::

    uv run --frozen python scripts/analysis_labeling.py candidates --workbook ../build/private/etiquetado_analisis.xlsx \\
        --conversion "C:/…/Conversión" --context-documents ../build/private/contexto_44_documentos.json
    uv run --frozen python scripts/analysis_labeling.py measure --workbook ../build/private/etiquetado_analisis.xlsx \\
        --conversion "C:/…/Conversión" --context-documents ../build/private/contexto_44_documentos.json \\
        --destination external --out ../build/private/analisis_copilot.json
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Final, cast

BACKEND: Final = Path(__file__).resolve().parents[1]
for _path in (BACKEND, BACKEND / "scripts"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from heldout_labeling import best_sentences  # noqa: E402
from measure_chat_answers import (  # noqa: E402
    PROJECT_ID,
    _Ctx,
    _published_invalid,
    _settings,
    connection_from_env,
    context_scope,
)

REQUESTS_SHEET: Final = "Peticiones"
PASSAGES_SHEET: Final = "Pasajes"
PASSAGE_HEADER: Final = ("id", "documento", "pasaje", "sección", "fragmento", "elemento", "notas")
YES: Final = frozenset({"sí", "si", "s", "x", "yes"})
NO: Final = frozenset({"no", "n"})
SNIPPET_CHARS: Final = 400
REPORT_VERSION: Final = 1

#: Puerta de F3 (PLAN, fijada antes de medir).
THRESHOLDS: Final[dict[str, float]] = {
    "coverage_min": 0.90,
    "precision_min": 0.80,
    "invalid_citations_published": 0.0,
    "max_passages": 300.0,
}


@dataclass(frozen=True)
class Request:
    rid: str
    text: str
    whole_scope: bool
    #: Petición de control (notas que empiezan por «Control»): no se esperan elementos; cuenta los que salgan.
    control: bool = False


def read_requests(workbook: Any) -> list[Request]:
    """Filas de «Peticiones» con petición escrita."""
    requests = []
    for row in workbook[REQUESTS_SHEET].iter_rows(min_row=2, max_col=4, values_only=True):
        rid, text, whole, notes = (str(v).strip() if v is not None else "" for v in (*row, None)[:4])
        if rid and text:
            control = notes.casefold().startswith("control")
            requests.append(Request(rid, text, whole.casefold() in YES, control))
    return requests


def read_marks(workbook: Any) -> dict[tuple[str, str, str], tuple[str, str]]:
    """``(id, documento, pasaje) -> (marca, notas)`` de «Pasajes»."""
    marks: dict[tuple[str, str, str], tuple[str, str]] = {}
    for row in workbook[PASSAGES_SHEET].iter_rows(min_row=2, max_col=7, values_only=True):
        rid, output, passage, mark, notes = row[0], row[1], row[2], row[5], row[6]
        if rid and output and passage:
            key = (str(rid).strip(), str(output).strip(), str(passage).strip())
            marks[key] = (str(mark or "").strip(), str(notes or "").strip())
    return marks


def _workbook(path: Path) -> Any:
    from openpyxl import Workbook, load_workbook

    if path.exists():
        workbook = load_workbook(path)
    else:
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = REQUESTS_SHEET
        sheet.append(["id", "petición", "todo el ámbito (sí/no)", "notas"])
    if PASSAGES_SHEET not in workbook.sheetnames:
        workbook.create_sheet(PASSAGES_SHEET).append(list(PASSAGE_HEADER))
    return workbook


def _index(conversion: Path, state: Path) -> None:
    from app.domain.passages.store import update
    from app.integrations.doc_organize.conversion_json import read_conversion_json

    state.mkdir(parents=True, exist_ok=True)
    update(state, conversion, folders=[], read_json=read_conversion_json)


def _visible(path: Path | None) -> Callable[..., bool] | None:
    return context_scope(json.loads(path.read_text(encoding="utf-8"))) if path else None


def candidates(args: argparse.Namespace) -> int:
    from app.domain.chat import analysis
    from app.domain.passages.query import retrieve_passages

    workbook = _workbook(args.workbook)
    requests = read_requests(workbook)
    marks = read_marks(workbook)
    visible = _visible(args.context_documents)
    rows: list[list[Any]] = []
    with tempfile.TemporaryDirectory() as tmp:
        state = Path(tmp) / "state"
        _index(args.conversion, state)
        for request in requests:
            found = retrieve_passages(
                state,
                analysis.search_text(request.text),
                visible=visible,
                limit=args.per_request,
                per_document=args.per_request,
            )
            for passage in sorted(found.passages, key=lambda p: (p.output, p.ordinal)):
                mark, notes = marks.get((request.rid, passage.output, passage.passage_id), ("", ""))
                snippet = best_sentences(passage.text, request.text, SNIPPET_CHARS)
                rows.append([request.rid, passage.output, passage.passage_id, passage.section, snippet, mark, notes])
    sheet = workbook[PASSAGES_SHEET]
    if sheet.max_row > 1:
        sheet.delete_rows(2, sheet.max_row - 1)
    for row in rows:
        sheet.append(row)
    workbook.save(args.workbook)
    kept = sum(1 for row in rows if row[5])
    print(f"Peticiones: {len(requests)}; pasajes: {len(rows)} ({kept} ya marcados)")
    return 0


def analyze_one(
    request: Request, *, settings: Any, connection: Any, destination: str, visible: Callable[..., bool] | None
) -> tuple[Any, Any]:
    """Analiza ``request`` con el camino del job; devuelve el resultado (o el código de error) y el estado."""
    from app.domain.chat import analysis
    from app.jobs.operations import chat

    state = chat.state._State(
        ctx=cast(Any, _Ctx(settings)),
        connection=connection,
        max_calls=settings.chat_analysis_max_calls,
        deadline=time.monotonic() + settings.chat_analysis_timeout_seconds,
    )
    state.destination = destination
    state.max_claims = analysis.MAX_ELEMENTS
    loaded = SimpleNamespace(
        turn_id=0,
        operation="analyze",
        request={"text": request.text, "whole_scope": request.whole_scope},
        scope=SimpleNamespace(visible=visible or (lambda *_: True), expected_keys=None),
        history=[],
        availability=None,
    )
    project = SimpleNamespace(
        id=PROJECT_ID, ai_local_only_folders=[], source_subpaths=[], ai_external_allowed=destination == "external"
    )
    state.phase("scope")
    try:
        outcome = chat.documents._analyze(state, cast(Any, project), cast(Any, loaded))
    except chat.state._TurnFailed as exc:
        return exc.code, state
    state.phase("done")
    return outcome, state


def score(outcome: Any, marked: dict[tuple[str, str], str], hashes: dict[tuple[str, str], str]) -> dict[str, Any]:
    """Cobertura y precisión de un análisis frente a las marcas ``(documento, pasaje) -> sí/no``."""
    expected = {key for key, mark in marked.items() if mark in YES}
    cited: set[tuple[str, str]] = set()
    judged = good = 0
    for claim in outcome.claims:
        keys = set()
        for sid, _quote in claim.citations:
            source = outcome.sources.get(sid)
            if source is not None:
                keys.add((source.passage.output, source.passage.passage_id))
        cited |= keys
        labels = {marked[key] for key in keys if key in marked and marked[key] in YES | NO}
        if labels:
            judged += 1
            good += int(bool(labels & YES))
    cited_hashes = {hashes[key] for key in cited if hashes.get(key)}
    covered = {key for key in expected if key in cited or (hashes.get(key) and hashes[key] in cited_hashes)}
    return {
        "expected": len(expected),
        "covered": len(covered),
        "coverage": round(len(covered) / len(expected), 4) if expected else None,
        "elements": len(outcome.claims),
        "judged": judged,
        "precision": round(good / judged, 4) if judged else None,
    }


def measure(args: argparse.Namespace) -> int:
    from app.domain.passages.query import passage_text

    workbook = _workbook(args.workbook)
    requests = read_requests(workbook)
    marks = read_marks(workbook)
    visible = _visible(args.context_documents)
    connection = connection_from_env(args.destination)
    results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as tmp:
        data_dir = Path(tmp) / "data"
        state_path = data_dir / "projects" / str(PROJECT_ID)
        _index(args.conversion, state_path)
        settings = _settings(data_dir, overrides={"chat_ai_parallel_calls": args.parallel})
        from app.core.config import Settings

        defaults = Settings.model_fields
        for name in ("chat_analysis_max_passages", "chat_analysis_max_calls", "chat_analysis_timeout_seconds"):
            setattr(settings, name, defaults[name].default)
        for request in requests:
            marked = {(o, p): m.casefold() for (rid, o, p), (m, _) in marks.items() if rid == request.rid and m}
            hashes: dict[tuple[str, str], str] = {}
            for output in {o for o, _ in marked}:
                doc = passage_text(state_path, output)
                for passage in doc.passages if doc else []:
                    hashes[(output, passage.passage_id)] = passage.content_hash
            started = time.perf_counter()
            outcome, state = analyze_one(
                request, settings=settings, connection=connection, destination=args.destination, visible=visible
            )
            seconds = round(time.perf_counter() - started, 1)
            row: dict[str, Any] = {
                "calls": state.calls,
                "prompt_tokens": state.prompt_tokens,
                "completion_tokens": state.completion_tokens,
                "seconds": seconds,
                "whole_scope": request.whole_scope,
                "control": request.control,
            }
            if isinstance(outcome, str):
                row |= {"error": outcome}
            else:
                analysis = outcome.extra.get("analysis", {})
                analysis_extra = outcome.extra.get("analysis", {})
                row |= score(outcome, marked, hashes) | {
                    "passages_sent": (analysis_extra.get("passages") or {}).get("sent"),
                    "status": outcome.status,
                    "documents": analysis.get("documents"),
                    "invalid_published": _published_invalid(outcome.claims, outcome.sources),
                    "warnings": sorted(set(outcome.warnings)),
                }
            results.append(row)
            print(f"{len(results)}/{len(requests)}", file=sys.stderr)
    report = {
        "report_version": REPORT_VERSION,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "parallel": args.parallel,
        "destination": args.destination,
        "model": connection.model_for("answer"),
        "thresholds": THRESHOLDS,
        "summary": summarize(results),
        "requests": results,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Informe: {args.out}")
    return 0


def summarize(results: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Medias de cobertura y precisión (sobre las peticiones con marcas) y totales de coste."""
    scored = [r for r in results if not r.get("control")]
    coverage = [r["coverage"] for r in scored if r.get("coverage") is not None]
    precision = [r["precision"] for r in scored if r.get("precision") is not None]
    controls = [r for r in results if r.get("control")]
    return {
        "requests": len(results),
        "errors": sum(1 for r in results if "error" in r),
        "coverage": round(sum(coverage) / len(coverage), 4) if coverage else None,
        "precision": round(sum(precision) / len(precision), 4) if precision else None,
        "invalid_published": sum(r.get("invalid_published", 0) for r in results),
        "control_requests": len(controls),
        "control_with_passages": sum(1 for r in controls if r.get("passages_sent")),
        "control_elements": sum(r.get("elements", 0) for r in controls),
        "calls": sum(r["calls"] for r in results),
        "prompt_tokens": sum(r["prompt_tokens"] for r in results),
        "max_seconds": max((r["seconds"] for r in results), default=0),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("candidates", "measure"):
        command = sub.add_parser(name)
        command.add_argument("--workbook", type=Path, required=True)
        command.add_argument("--conversion", type=Path, required=True)
        command.add_argument("--context-documents", type=Path)
        if name == "candidates":
            command.add_argument("--per-request", type=int, default=300, help="Pasajes candidatos por petición")
        else:
            command.add_argument("--destination", choices=("local", "external"), default="external")
            command.add_argument("--out", type=Path, required=True)
            command.add_argument(
                "--parallel", type=int, choices=range(1, 5), default=1, help="Partes a la vez (chat_ai_parallel_calls)"
            )
    args = parser.parse_args(argv)
    return candidates(args) if args.command == "candidates" else measure(args)


if __name__ == "__main__":
    raise SystemExit(main())
