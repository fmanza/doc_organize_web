"""Peticiones y resultados del contexto: carpetas origen, petición de construcción, documentos y errores."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any, Final, Literal

from app.db.json_shapes import AxisSummary, DecisionIssueSummary, DomainSummary, ProvenanceSummary, VersionGroupSummary

if TYPE_CHECKING:
    from app.integrations.doc_organize.ai import AiConnection


#: Caracteres máximos de un error de doc_organize que se guardan (pueden llevar rutas: el job los limpia).
MAX_ERROR_CHARS: Final = 500


TEMPLATE_SOURCE: Final = "plantilla"


#: Dentro de otras palabras (``substring``, como siempre) o solo palabras y frases completas (``word``).
KeywordMatch = Literal["substring", "word"]


CANCEL_POLL_SECONDS: Final = 1.0


class ContextFolderInvalidError(Exception):
    """La carpeta reorganizada de ``context.json`` no es la de la vista previa confirmada del borrado."""


class TemplateInvalidError(Exception):
    """El Markdown no es una plantilla o manifiesto de taxonomía válido; el mensaje es el de doc_organize."""


@dataclass(frozen=True)
class SourceFolder:
    """Carpeta de origen del proyecto para reunir sus documentos convertidos.

    Attributes:
        folder: Carpeta relativa a la ubicación de origen (``""`` = raíz).
        root: Carpeta real (resuelta) en el contenedor.
        cache_db: ``cache.db`` de la carpeta en el estado del proyecto.
        conversion_dir: Carpeta de sus conversiones (``Conversión/<carpeta>``).
        skip: Si una ruta absoluta de la caché queda fuera por la exclusión efectiva del proyecto (web 2.7, ADR-017):
            sigue en la caché, pero no se usa para el contexto ni lo que lo lee.
        extension_in_output: Las conversiones de la carpeta conservan la extensión del original (3.19.0).
    """

    folder: str
    root: Path
    cache_db: Path
    conversion_dir: Path
    skip: Callable[[str], bool] | None = field(default=None, compare=False, repr=False)
    extension_in_output: bool = False


def location_root(folder: SourceFolder) -> Path:
    """Raíz de la ubicación de origen de ``folder`` (``folder.root`` sin los niveles de ``folder.folder``).

    La muestra del borrador muestra las carpetas relativas a ella (``2024/obras``), nunca por encima (G36), y es la raíz
    de escaneo de las decisiones (W5): ``document_key`` = ``<carpeta>/<ruta>``, la misma que ve el usuario.
    """
    levels = len(PurePosixPath(folder.folder).parts)
    return folder.root.parents[levels - 1] if levels else folder.root


def scan_roots(folders: list[SourceFolder]) -> list[str]:
    """Raíces de escaneo de un proyecto para las claves de los documentos (``scan_roots``/``roots`` de doc_organize)."""
    return sorted({str(location_root(folder)) for folder in folders})


@dataclass(frozen=True)
class ContextRequest:
    """Una construcción del contexto.

    Attributes:
        output_root: Carpeta real del proyecto en el destino (``root_path`` de doc_organize).
        candidate_domains: Catálogo propio (un eje), o ``None``.
        manifest_markdown: Plantilla o manifiesto (dos ejes) ya validado en la API, o ``None``.
        template_name: Plantilla de la que viene ``manifest_markdown`` (solo informativo en ``context.json``).
        build_site: Generar y construir el sitio Zensical; si no, se borra el que hubiera.
        site_timeout: Segundos máximos de ``zensical build``.
        ai: Conexión de la familia ``litellm`` (doc_organize 2.0, cliente único), o ``None`` = sin IA.
        ai_scope: Qué clasifica la IA (``ContextBuilder.build(ai_scope=)``): ``off``, ``unclassified`` (lo que las
            reglas dejan sin clasificar, la Sub-fase B de 1.x), ``missing_axes``, ``all`` (2.7.0: todos los documentos;
            la IA sustituye lo de las reglas en los ejes que organizan) o ``all_axes`` (2.8.0: lo de ``all`` y, en la
            misma llamada, los ejes de etiqueta vacíos, que solo se rellenan).
        enrich: Descripción y palabras clave con IA de los documentos que no las declaran (1.5.0, tarea ``enrich``).
    """

    name: str
    created_at: datetime
    output_root: Path
    folders: list[SourceFolder]
    output_folder_name: str
    candidate_domains: list[str] | None = None
    manifest_markdown: str | None = None
    template_name: str | None = None
    threshold: float = 0.5
    build_site: bool = True
    site_timeout: float | None = None
    ai: AiConnection | None = None
    ai_scope: str = "off"
    enrich: bool = False
    #: Sub-fase semántica (W6, G4; ``build(semantic=, semantic_threshold=)``): embeddings con la tarea ``embed``.
    semantic: bool = False
    semantic_threshold: float = 0.75
    versions: str = "all"
    #: doc_organize 4.1.0 (``build(keyword_match=)``): cómo se buscan las palabras clave de los ejes que organizan.
    keyword_match: KeywordMatch = "substring"
    #: doc_organize 2.5.0 (``build(version_across_extensions=)``): agrupar versiones aunque cambie el formato.
    version_across_extensions: bool = False
    #: Redactar credenciales en el sitio publicado (``SiteGenerator.generate(redact_credentials=)``, D7); lo que va a
    #: la IA lo redacta ``AiSettings.redact_credentials`` (``AiConnection``).
    redact_credentials: bool = True


@dataclass(frozen=True)
class AxisValueDoc:
    """Un valor de un eje de un documento (``AxisValue`` de doc_organize 2.0), sin la cita (solo si se verificó)."""

    axis: str
    slug: str
    name: str
    confidence: float | None
    classified_by: str | None
    evidence_verified: bool | None = None
    #: Cita literal del documento que dio la IA (2.0, D10); ``None`` sin cita.
    evidence: str | None = None


@dataclass(frozen=True)
class ContextDoc:
    """Documento del contexto: ``source_path`` absoluto (el job lo hace relativo) y copia relativa a ``output_root``."""

    domain_slug: str | None
    title: str
    document_type: str | None
    material_type: str | None
    material_type_name: str | None
    source_path: str
    organized_path: str | None
    failed: bool = False
    classified_by: str | None = None
    # 1.5.0: propiedades del documento y trazabilidad de la clasificación (``DomainDocument``).
    author: str | None = None
    description: str | None = None
    keywords: list[str] = field(default_factory=list)
    language: str | None = None
    ai_filled: list[str] = field(default_factory=list)
    rules_domain: str | None = None
    rules_confidence: float | None = None
    ai_domain: str | None = None
    ai_confidence: float | None = None
    ai_reasoning: str | None = None
    material_type_confidence: float | None = None
    #: doc_organize 2.7.0: lo que asignaron las reglas en el tipo de material aunque lo sustituyera la IA.
    rules_material_type: str | None = None
    rules_material_type_confidence: float | None = None
    #: Sin clasificar (1.6.0): ``incomplete_artifacts`` o ``below_threshold``; nulo si está clasificado o el contexto es
    #: anterior a 1.6.0.
    unclassified_reason: str | None = None
    #: Valores de todos los ejes (doc_organize 2.0, ``classification``): organizadores y los que solo etiquetan.
    axes: list[AxisValueDoc] = field(default_factory=list)
    # W5: clave de las decisiones, huella del original y versión del documento.
    document_key: str | None = None
    source_sha256: str | None = None
    version: str | None = None
    version_group: str | None = None
    is_current: bool | None = None


@dataclass
class ContextOutcome:
    """Resultado de una construcción.

    Attributes:
        domains: ``slug``, ``name``, ``description``, ``status`` y ``documents`` de cada dominio.
        failed: ``(ruta absoluta, error)`` de los documentos que no se pudieron copiar (G27).
        missing: Documentos convertidos de la caché cuyo original ya no está en el origen (no entran).
        site_error: Por qué no se construyó el sitio, en una línea (``SiteBuildError.cause``; puede llevar rutas: el
            job lo limpia).
        site_search_excluded: Páginas del sitio que doc_organize sacó del buscador porque superan el límite del
            índice de Zensical (rutas relativas a la carpeta reorganizada); se siguen navegando.
        ai: Recuento de la IA (``classification_stats``), o ``None`` si no se usó.
        enrichment: Recuento de las descripciones con IA (``enrichment_stats``, 1.5.0), o ``None`` si no se usó.
        built_with_version: Versión de doc_organize que construyó el contexto (1.5.0).
        ai_classification_model: Modelo de la clasificación con IA, si se ejecutó (1.5.0).
        ai_enrichment_model: Modelo del enriquecimiento con IA, si se ejecutó (1.5.0).
    """

    output_folder_name: str = ""
    domains: list[DomainSummary] = field(default_factory=list)
    documents: list[ContextDoc] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)
    missing: int = 0
    site_built: bool = False
    site_error: str | None = None
    site_search_excluded: list[str] = field(default_factory=list)
    ai: dict[str, Any] | None = None
    enrichment: dict[str, Any] | None = None
    built_with_version: str | None = None
    ai_classification_model: str | None = None
    ai_enrichment_model: str | None = None
    #: Ejes del contexto (``Context.taxonomy_axes``) sin palabras clave ni ejemplos (doc_organize 2.0).
    taxonomy_axes: list[AxisSummary] = field(default_factory=list)
    #: Con qué prompt y modelo se hizo cada tarea de IA (``Context.ai_provenance``, 2.0): ``task``, ``prompt_id``,
    #: ``version``, ``source``, ``sha256`` y ``model``.
    ai_provenance: list[ProvenanceSummary] = field(default_factory=list)
    #: W5: cola de revisión (``review_queue``) y decisiones aplicadas y no aplicadas de la construcción.
    review: list[dict[str, Any]] = field(default_factory=list)
    decisions_applied: int = 0
    #: Documentos que una persona excluyó y han quedado fuera (``Context.excluded_documents``).
    excluded: int = 0
    stale_decisions: list[DecisionIssueSummary] = field(default_factory=list)
    orphan_decisions: list[DecisionIssueSummary] = field(default_factory=list)
    #: W6 (G4): recuento de la sub-fase semántica (``ai_stats.semantic_classification``), o ``None`` sin ella.
    semantic: dict[str, Any] | None = None
    #: W6 (F5): modo de versiones, grupos (rutas del contenedor: el job las hace relativas) y versiones antiguas fuera
    #: del contexto (``current_only``).
    versions_mode: str | None = None
    versions_across_extensions: bool | None = None
    version_groups: list[VersionGroupSummary] = field(default_factory=list)
    superseded: list[str] = field(default_factory=list)


class DecisionInvalidError(Exception):
    """La decisión no es válida para doc_organize (``ClassificationDecision``); el mensaje dice por qué."""


class DecisionsUnreadableError(Exception):
    """``decisions.json`` está dañado o no es un fichero normal (``DecisionsUnreadableError`` de doc_organize 4.1.0).

    Sin mensaje: el de doc_organize lleva la ruta del contenedor.
    """


def _project(name: str, output_root: Path, created_at: datetime) -> Any:
    from doc_organize import Project

    return Project(name=name, root_path=str(output_root), created_at=created_at.isoformat())
