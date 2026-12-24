"""Construcción y borrado del contexto: clasificar, reorganizar, sitio y resultado para la base de datos."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

from app.db.json_shapes import AxisSummary, DecisionIssueSummary, DomainSummary
from app.integrations.doc_organize.context.freshness import converted_documents
from app.integrations.doc_organize.context.paths import check_folder_name
from app.integrations.doc_organize.context.requests import (
    CANCEL_POLL_SECONDS,
    MAX_ERROR_CHARS,
    TEMPLATE_SOURCE,
    AxisValueDoc,
    ContextDoc,
    ContextFolderInvalidError,
    ContextOutcome,
    ContextRequest,
    DecisionsUnreadableError,
    TemplateInvalidError,
    _project,
    scan_roots,
)
from app.integrations.doc_organize.context.templates import TemplateInfo, parse_template
from app.integrations.doc_organize.projects import DocOrganizeOperationError


def save_manifest(output_root: Path, text: str, *, name: str, created_at: datetime) -> TemplateInfo:
    """Valida y escribe ``taxonomy_manifest.md`` (``save_taxonomy_manifest``).

    Raises:
        TemplateInvalidError: El Markdown no es un manifiesto válido.
        DocOrganizeOperationError: No se pudo escribir.
    """
    from doc_organize import DocOrganizeError, TaxonomyManifestError, TaxonomyTemplateError, save_taxonomy_manifest

    info = parse_template(text)
    try:
        asyncio.run(save_taxonomy_manifest(_project(name, output_root, created_at), text))
    except (TaxonomyManifestError, TaxonomyTemplateError) as exc:
        raise TemplateInvalidError(str(exc)) from None
    except (DocOrganizeError, OSError) as exc:
        raise DocOrganizeOperationError("No se pudo guardar el manifiesto de taxonomía.") from exc
    return info


def _organized(document: Any, output_folder_name: str) -> str:
    """Copia del original en la carpeta reorganizada, relativa a la carpeta del proyecto: junto al ``.md`` copiado
    (``DomainDocument.organized_path``, que ya desambigua los nombres repetidos, L-8d)."""
    folder = PurePosixPath(str(document.organized_path)).parent
    return PurePosixPath(output_folder_name, folder, Path(document.source_path).name).as_posix()


def _traceability(document: Any) -> dict[str, Any]:
    """Campos 1.5.0 de ``DomainDocument`` para ``ContextDoc`` (``ai_filled`` son ``StrEnum`` o texto)."""
    return {
        "author": document.author,
        "description": document.description,
        "keywords": list(document.keywords),
        "language": document.language,
        "ai_filled": [str(getattr(item, "value", item)) for item in document.ai_filled],
        "rules_domain": document.rules_domain,
        "rules_confidence": document.rules_confidence,
        "ai_domain": document.ai_domain,
        "ai_confidence": document.ai_confidence,
        "ai_reasoning": document.ai_reasoning,
        "material_type_confidence": document.material_type_confidence,
        "rules_material_type": document.rules_material_type,
        "rules_material_type_confidence": document.rules_material_type_confidence,
    }


def _axes(classification: Any) -> list[AxisValueDoc]:
    """Valores de ``DocumentClassification.axes`` (``AxisValue``), en el orden de la librería."""
    if classification is None:
        return []
    return [
        AxisValueDoc(
            axis=str(key),
            slug=str(value.slug),
            name=str(value.name),
            confidence=value.confidence,
            classified_by=str(value.classified_by) if value.classified_by else None,
            evidence_verified=value.evidence_verified,
            evidence=value.evidence,
        )
        for key, values in classification.axes.items()
        for value in values
    ]


def _taxonomy_axes(context: Any) -> list[AxisSummary]:
    """``Context.taxonomy_axes`` para ``project_contexts.taxonomy_axes`` (sin palabras clave ni ejemplos)."""
    return [
        {
            "key": axis.key,
            "name": axis.name,
            "description": axis.description,
            "multiple": bool(axis.multiple),
            "organizes": axis.organizes,
            "values": [{"slug": entry.slug, "name": entry.name} for entry in axis.entries],
        }
        for axis in context.taxonomy_axes
    ]


def _unclassified(context: Any, keys: dict[str, str] | None = None) -> list[ContextDoc]:
    """Documentos sin clasificar (G42, doc_organize 1.6.0): con su motivo, lo que propusieron las reglas y sus
    propiedades si ``unclassified_details`` los trae (uno por ruta, en el mismo orden); si no (contexto de 1.5.0 o
    detalle dañado), solo el nombre y la extensión, como hasta 1.5.0."""
    keys = keys or {}
    details = list(getattr(context, "unclassified_details", None) or [])
    paths = list(context.unclassified_documents)
    if [detail.source_path for detail in details] == paths:
        return [
            ContextDoc(
                domain_slug=None,
                title=detail.title or Path(detail.source_path).name,
                document_type=detail.document_type,
                material_type=None,
                material_type_name=None,
                source_path=detail.source_path,
                organized_path=None,
                author=detail.author,
                description=detail.description,
                keywords=list(detail.keywords),
                language=detail.language,
                rules_domain=detail.rules_domain,
                rules_confidence=detail.rules_confidence,
                unclassified_reason=str(detail.reason),
                axes=_axes(getattr(detail, "classification", None)),
                document_key=keys.get(detail.source_path),
                source_sha256=detail.source_sha256,
                version=detail.version,
                version_group=detail.version_group,
                is_current=detail.is_current,
            )
            for detail in details
        ]
    return [
        ContextDoc(
            domain_slug=None,
            title=Path(path).name,
            document_type=Path(path).suffix.lstrip(".").lower() or None,
            material_type=None,
            material_type_name=None,
            source_path=path,
            organized_path=None,
            document_key=keys.get(path),
        )
        for path in paths
    ]


def _issue(issue: Any) -> DecisionIssueSummary:
    return {
        "decision_id": str(issue.decision_id),
        "document_key": str(issue.document_key),
        "reason": str(issue.reason),
        "detail": issue.detail,
    }


def _stale(context: Any, roots: list[str], hashes: dict[str, str | None]) -> list[DecisionIssueSummary]:
    """``Context.stale_decisions``, señalando las exclusiones que se mantienen aunque cambiara el original (4.1.0).

    Se reconocen porque el documento está en ``excluded_documents``, no por el texto de ``detail``.
    """
    from doc_organize import document_keys

    excluded = {key: path for path, key in document_keys(context.excluded_documents, roots or None).items()}
    issues: list[DecisionIssueSummary] = []
    for item in context.stale_decisions:
        issue = _issue(item)
        path = excluded.get(issue["document_key"]) if issue["reason"] == "source_changed" else None
        if path is not None:
            issue["still_excluded"] = True
            issue["source_sha256"] = hashes.get(path)
        issues.append(issue)
    return issues


def _outcome(
    context: Any,
    failed: list[tuple[str, str]],
    missing: int,
    roots: list[str],
    hashes: dict[str, str | None],
) -> ContextOutcome:
    from doc_organize import document_keys, review_queue

    failed_paths = {path for path, _ in failed}
    sources = [d.source_path for domain in context.domains for d in domain.documents]
    sources += [detail.source_path for detail in context.unclassified_details] + list(context.unclassified_documents)
    keys = document_keys(sources, roots or None)
    docs: list[ContextDoc] = []
    domains: list[DomainSummary] = []
    for domain in context.domains:
        domains.append(
            {
                "slug": domain.slug,
                "name": domain.name,
                "description": domain.description,
                "status": str(domain.status.value),
                "documents": len(domain.documents),
            }
        )
        for document in domain.documents:
            organized = _organized(document, context.output_folder_name)
            docs.append(
                ContextDoc(
                    domain_slug=domain.slug,
                    title=document.title,
                    document_type=document.document_type,
                    material_type=document.material_type,
                    material_type_name=document.material_type_name,
                    source_path=document.source_path,
                    organized_path=None if document.source_path in failed_paths else organized,
                    failed=document.source_path in failed_paths,
                    classified_by=str(document.classified_by) if document.classified_by else None,
                    axes=_axes(document.classification),
                    document_key=keys.get(document.source_path),
                    source_sha256=document.source_sha256,
                    version=document.version,
                    version_group=document.version_group,
                    is_current=document.is_current,
                    **_traceability(document),
                )
            )
    docs.extend(_unclassified(context, keys))
    return ContextOutcome(
        output_folder_name=context.output_folder_name,
        domains=domains,
        documents=docs,
        failed=failed,
        missing=missing,
        site_built=bool(context.site_built),
        built_with_version=context.built_with_version,
        ai_classification_model=context.model_for_task("classify") if context.ai_stats.scope != "off" else None,
        ai_enrichment_model=context.model_for_task("enrich") if context.ai_stats.enrich else None,
        taxonomy_axes=_taxonomy_axes(context),
        ai_provenance=[
            {
                "task": str(item.task),
                "prompt_id": str(item.prompt_id),
                "version": str(item.version),
                "source": str(item.source),
                "sha256": str(item.sha256),
                "model": str(item.model),
            }
            for item in context.ai_provenance
        ],
        review=[item.model_dump() for item in review_queue(context, roots=roots or None)],
        decisions_applied=int(context.decisions_applied),
        excluded=len(context.excluded_documents),
        stale_decisions=_stale(context, roots, hashes),
        orphan_decisions=[_issue(issue) for issue in context.orphan_decisions],
        versions_mode=str(context.versions_mode),
        versions_across_extensions=bool(context.versions_across_extensions),
        version_groups=[
            {
                "key": str(group.key),
                "members": list(group.members),
                "versions": list(group.versions),
                "current": str(group.current),
                "confirmed": bool(group.confirmed),
            }
            for group in context.version_groups
        ],
        superseded=list(context.superseded_documents),
    )


def build_context(
    request: ContextRequest,
    *,
    on_progress: Callable[[str, int, int | None, str | None], None],
    is_cancelled: Callable[[], bool],
    critical: Callable[[], AbstractContextManager[None]],
) -> ContextOutcome | None:
    """Clasifica, reorganiza y (si se pide) construye el sitio; guarda ``context.json``.

    Clasificar y copiar se cancelan entre documentos con el ``CancelToken`` de doc_organize (L-2; la copia, desde la
    4.1.0), antes de guardar nada (``None``): siguen el contexto, su historial y el sitio anteriores. La copia es incremental: solo
    rehace lo que difiere de su origen, y tras una cancelación o un corte la siguiente continúa desde ahí. Construir el
    sitio y guardar van dentro de ``critical()`` (el worker no corta el subproceso): cambian lo publicado.

    Raises:
        TemplateInvalidError: El manifiesto no es válido.
        DecisionsUnreadableError: ``decisions.json`` está dañado: no se sabe qué excluyó una persona y no se guarda
            nada; el contexto anterior sigue como estaba.
        DocOrganizeOperationError: doc_organize no pudo clasificar, copiar o guardar (mensaje genérico).
    """
    from doc_organize import (
        CancelToken,
        ContextBuilder,
        ContextRegistry,
        DocOrganizeError,
        OperationCancelledError,
        Reorganizer,
        SiteBuildError,
        SiteGenerator,
        TaxonomyTemplateError,
        parse_taxonomy_template,
    )
    from doc_organize import DecisionsUnreadableError as LibraryUnreadableError

    from app.integrations.doc_organize.ai import build_limits, classification_stats, enrichment_stats, llm_client

    uses_ai = request.ai_scope != "off" or request.enrich or request.semantic
    if uses_ai and request.ai is None:
        raise ValueError("La clasificación o las descripciones con IA necesitan la conexión de la familia litellm")
    if is_cancelled():
        return None
    on_progress("context_gather", 0, None, None)
    documents, missing = converted_documents(request.folders)
    manifest = None
    if request.manifest_markdown is not None:
        try:
            manifest = parse_taxonomy_template(request.manifest_markdown, source=TEMPLATE_SOURCE)
        except TaxonomyTemplateError as exc:
            raise TemplateInvalidError(str(exc)) from None
    project = _project(request.name, request.output_root, request.created_at)
    roots = scan_roots(request.folders)  # W5: claves de las decisiones relativas a la raíz de la ubicación
    failed: list[tuple[str, str]] = []
    token = CancelToken()
    stop = threading.Event()

    def _bridge() -> None:  # une la cancelación del job (BD) con el CancelToken de la librería (G2)
        while True:
            if is_cancelled():
                token.cancel()
                return
            if stop.wait(CANCEL_POLL_SECONDS):
                return

    async def _copied(index: int, total: int, path: str) -> None:
        on_progress("context_reorganize", index, total, path)

    async def _failed(index: int, total: int, path: str, error: str) -> None:
        failed.append((path, error[:MAX_ERROR_CHARS]))
        on_progress("context_reorganize", index, total, path)

    def _ai_progress(event: Any) -> None:  # un documento enviado a la IA: clasificar (Sub-fase B) o describir (1.5.0)
        stage = "context_enrichment" if event.phase == "enrichment" else "context_ai"
        on_progress(stage, int(event.processed), int(event.total) if event.total else None, None)

    class _PublishingRegistry(ContextRegistry):  # type: ignore[misc]  # doc_organize no trae tipos
        """Copia los documentos y construye el sitio justo antes de guardar el contexto.

        ``ContextBuilder.build`` guarda el contexto y apunta la construcción en el historial como último paso. Copiando
        aquí, cancelar durante la copia no deja ni un contexto nuevo ni una línea en el historial.
        """

        site_error: str | None = None
        search_excluded: Sequence[str] = ()

        async def save_context(self, project: Any, context: Any) -> None:
            on_progress("context_classify", len(documents), len(documents), None)
            total = sum(len(domain.documents) for domain in context.domains)
            on_progress("context_reorganize", 0, total, None)
            await Reorganizer().reorganize(
                project,
                context,
                on_document_copied=_copied,
                on_document_failed=_failed,
                incremental=True,
                cancel_token=token,
            )
            context.reorganized = True
            with critical():
                await self._build_site(project, context)
                await super().save_context(project, context)

        async def _build_site(self, project: Any, context: Any) -> None:
            generator = SiteGenerator()
            context.site_generated = context.site_built = False
            if not request.build_site:
                await generator.delete_site(project)
                return
            on_progress("context_site", 0, None, None)
            try:
                # 3.5.3: también falla aquí, si una página no se puede redactar; el contexto se guarda igualmente.
                site = await generator.generate(
                    project, context, build=False, redact_credentials=request.redact_credentials
                )
                self.search_excluded = list(site.search_excluded)
                context.site_generated = True
                await generator.build_site(project, timeout=request.site_timeout)
            except SiteBuildError as exc:
                # La causa es la última línea de la salida de Zensical: recortar str(exc) por el principio la perdía.
                self.site_error = (exc.cause or str(exc))[:MAX_ERROR_CHARS]
            else:
                context.site_built = True

    registry = _PublishingRegistry()

    async def _classify() -> Any:
        kwargs: dict[str, Any] = {
            "candidate_domains": request.candidate_domains or None,
            "threshold": request.threshold,
            "output_folder_name": request.output_folder_name,
            "taxonomy_manifest": manifest,
            "taxonomy_template_name": request.template_name if manifest is not None else None,
            "versions": request.versions,
            "version_across_extensions": request.version_across_extensions,
            "keyword_match": request.keyword_match,
            "scan_roots": roots,
            "cancel_token": token,
        }
        if not uses_ai or request.ai is None:
            return await ContextBuilder(registry).build(project, documents, **kwargs)
        tasks: list[Any] = (["classify"] if request.ai_scope != "off" else []) + (["enrich"] if request.enrich else [])
        # Los límites son argumentos comunes de build(); cada fase cuenta su propio presupuesto (doc_organize 1.5.0).
        kwargs |= {
            "on_progress": _ai_progress,
            "ai_scope": request.ai_scope,
            "enrich": request.enrich,
            "semantic": request.semantic,
            "semantic_threshold": request.semantic_threshold,
            **build_limits(request.ai, tasks),
        }
        async with llm_client(request.ai) as llm:
            return await ContextBuilder(registry).build(project, documents, llm=llm, **kwargs)

    async def _run() -> ContextOutcome | None:
        on_progress("context_classify", 0, len(documents), None)
        if is_cancelled():  # sin esperar al hilo: el primer punto de parada de doc_organize es al empezar
            token.cancel()
        try:
            context = await _classify()
        except OperationCancelledError:
            return None
        outcome = _outcome(context, failed, missing, roots, {str(d.source_path): d.source_sha256 for d in documents})
        outcome.site_error = registry.site_error
        outcome.site_search_excluded = list(registry.search_excluded)
        outcome.ai = classification_stats(context) if request.ai_scope != "off" else None
        outcome.enrichment = enrichment_stats(context) if request.enrich else None
        if request.semantic:
            phase = context.ai_stats.semantic_classification
            outcome.semantic = {
                "enabled": bool(context.ai_stats.semantic),
                "embedded": int(phase.sent),
                "cached": int(phase.cached),
                "assigned": int(phase.assigned),
                "failed": int(phase.failed),
                "prompt_tokens": int(phase.prompt_tokens),
                "model": context.model_for_task("embed"),
            }
            # rc2: tamaño del índice de embeddings (``.doc_organize/embeddings/`` del destino), todos los modelos.
            from doc_organize import embedding_index_info

            indexes = await asyncio.to_thread(embedding_index_info, request.output_root)
            outcome.semantic["index_vectors"] = sum(int(info.vectors) for info in indexes)
            outcome.semantic["index_bytes"] = sum(int(info.size_bytes) for info in indexes)
        return outcome

    watcher = threading.Thread(target=_bridge, name="dow-context-cancel", daemon=True)
    watcher.start()
    try:
        return asyncio.run(_run())
    except LibraryUnreadableError as exc:
        raise DecisionsUnreadableError() from exc
    except (DocOrganizeError, OSError) as exc:
        raise DocOrganizeOperationError("doc_organize no pudo construir el contexto.") from exc
    finally:
        stop.set()


def delete_context(output_root: Path, *, name: str, created_at: datetime, expected_folder: str | None) -> bool:
    """Borra la carpeta reorganizada, el sitio y ``context.json``/``domains/`` (``False`` si no había ``context.json``).

    ``expected_folder`` es la carpeta de la vista previa confirmada: si ``context.json`` dice otra, no se borra nada.
    Sin ``context.json`` se borra la carpeta de la vista previa. Uno no válido (G32: lo rechaza doc_organize al leerlo)
    no se borra: hay que reconstruir antes.

    Raises:
        ContextFolderInvalidError: La carpeta de ``context.json`` no es la de la vista previa.
        DocOrganizeOperationError: No se pudo borrar (p. ej. la carpeta reorganizada pasa por un enlace).
    """
    from doc_organize import (
        Context,
        ContextNotFoundError,
        ContextRegistry,
        DocOrganizeError,
        Reorganizer,
        SiteGenerator,
    )

    project = _project(name, output_root, created_at)

    async def _run() -> bool:
        registry = ContextRegistry()
        try:
            context = await registry.load_context(project)
        except ContextNotFoundError:
            if expected_folder is not None and check_folder_name(expected_folder) is None:
                await Reorganizer().delete_output(
                    project, Context(project_name=name, output_folder_name=expected_folder)
                )
            await SiteGenerator().delete_site(project)
            return False
        folder = str(context.output_folder_name)
        if folder != expected_folder:
            raise ContextFolderInvalidError()
        await Reorganizer().delete_output(project, context)
        await SiteGenerator().delete_site(project)
        await registry.delete_context(project)
        return True

    try:
        return asyncio.run(_run())
    except (DocOrganizeError, OSError) as exc:
        raise DocOrganizeOperationError("doc_organize no pudo borrar el contexto.") from exc
