"""Chat documental (fase 12 sin IA, fase 13 con IA): conversaciones, turnos, fuentes y opciones del ámbito."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.api.v1.schemas._common import _Out

#: Valor de eje ``clave:slug`` (mismo patrón que los filtros de Contexto).
AxisValue = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,40}:[a-z0-9-]{1,128}$")]
ScopeValue = Annotated[str, StringConstraints(max_length=4096)]


class ChatScopeIn(BaseModel):
    """Ámbito del turno (§5). Por defecto, el contexto organizado y solo versiones vigentes. ``domains`` admite ``""``
    para «sin clasificar»."""

    model_config = ConfigDict(extra="forbid")

    corpus: Literal["context", "all"] = Field(
        default="context", description="context: contexto organizado; all: todos los convertidos (explícito)"
    )
    versions: Literal["current", "all"] = "current"
    folders: list[ScopeValue] = Field(default_factory=list, max_length=50)
    domains: list[Annotated[str, StringConstraints(max_length=128)]] = Field(default_factory=list, max_length=50)
    material_types: list[Annotated[str, StringConstraints(max_length=128)]] = Field(default_factory=list, max_length=50)
    axes: list[AxisValue] = Field(default_factory=list, max_length=20)


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=200)


class ConversationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)


class ConversationOut(_Out):
    id: int
    project_id: int
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationPage(BaseModel):
    items: list[ConversationOut]
    total: int


#: Longitud máxima del texto de una búsqueda sin IA y de una pregunta con IA.
SEARCH_TEXT_MAX = 200
QUESTION_MAX = 2000
OutputPath = Annotated[str, StringConstraints(min_length=1, max_length=4096)]


class AssistantUse(BaseModel):
    """Asistente o plantilla con que se hace el turno (fase 14): ``ref`` (id o ``builtin.<clave>``), versión publicada y
    valores de sus variables. El servidor rellena la plantilla, comprueba la operación y guarda la versión usada."""

    model_config = ConfigDict(extra="forbid")

    ref: str = Field(pattern=r"^(\d{1,12}|builtin\.[a-z_]{1,40})$")
    version: int = Field(ge=1)
    variables: dict[str, Annotated[str, Field(max_length=4096)]] = Field(default_factory=dict, max_length=10)


class TurnCreate(BaseModel):
    """Turno. Sin IA (respuesta inmediata, 201): ``search`` (``text`` ≤ 200 y ``search_mode``), ``count``
    (``group_by``) y ``list`` (``list_filter`` y ``list_value``). Con IA (fase 13, 202: se encola): ``answer``
    (``text``: la pregunta, ≤ 2000), ``summarize`` (``output``: el Markdown del documento; ``text`` opcional con
    indicaciones) y ``compare`` (``outputs``: versión A y versión B). ``client_turn_id`` hace el envío idempotente (el
    mismo id devuelve el turno ya guardado)."""

    model_config = ConfigDict(extra="forbid")

    client_turn_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    operation: Literal["search", "count", "list", "answer", "summarize", "compare"]
    scope: ChatScopeIn = Field(default_factory=ChatScopeIn)
    text: str | None = Field(default=None, max_length=QUESTION_MAX)
    output: OutputPath | None = Field(default=None, description="summarize: Markdown relativo a Conversión/")
    outputs: list[OutputPath] | None = Field(
        default=None,
        min_length=2,
        max_length=2,
        description="compare: [versión A, versión B] (relativos a Conversión/)",
    )
    search_mode: Literal["auto", "words", "phrase", "code"] = "auto"
    include_hidden: bool = Field(default=False, description="Incluir índices y texto repetido (marcas de agua)")
    group_by: Literal["domain", "material_type", "folder", "classification", "version"] = "domain"
    list_filter: Literal["all", "domain", "material_type", "unclassified"] = "all"
    list_value: str | None = Field(default=None, max_length=128)
    assistant: AssistantUse | None = Field(default=None, description="Asistente o plantilla usada (fase 14)")

    @model_validator(mode="after")
    def _fields_of_the_operation(self) -> TurnCreate:
        if self.assistant is not None:
            return self  # el texto y los documentos salen de las variables del asistente
        if self.operation == "search" and self.text is not None and len(self.text) > SEARCH_TEXT_MAX:
            raise ValueError(f"El texto de una búsqueda tiene como mucho {SEARCH_TEXT_MAX} caracteres")
        if self.operation == "summarize" and not self.output:
            raise ValueError("«output» es obligatorio al resumir")
        if self.operation == "compare" and not self.outputs:
            raise ValueError("«outputs» (dos versiones) es obligatorio al comparar")
        if self.operation == "compare" and self.outputs and self.outputs[0] == self.outputs[1]:
            raise ValueError("Para comparar hacen falta dos documentos distintos")
        return self


class SourceOut(BaseModel):
    """Fuente ``S<ordinal>`` con su localizador. ``state``: ok, changed (versión anterior; puede no coincidir) o
    unavailable (la fuente ya no está)."""

    ordinal: int
    output: str = Field(description="Markdown relativo a Conversión/ (abre el visor)")
    title: str
    section: str
    page_numbers: list[int]
    kind: Literal["text", "table", "generated", "index", "repeated", "aggregate"]
    quote: str = Field(description="Cita literal (≤ 300 caracteres) para resaltarla en el visor")
    snippet: str = Field(description="Fragmento; las coincidencias van entre U+0002 y U+0003 (texto, nunca HTML)")
    passage_id: str
    context_key: str | None
    state: Literal["ok", "changed", "unavailable"]
    source_id: str | None = Field(
        default=None, description="Id de la fuente en un turno con IA (S3; A1/B2 al comparar); null sin IA"
    )


class AiCitationOut(BaseModel):
    source_id: str
    quote: str | None


class AiClaimOut(BaseModel):
    """Afirmación conservada tras validar las citas (nunca «verificada»: se comprobó que la cita está en la fuente)."""

    text: str
    kind: Literal["documented", "inference"]
    generated: bool = Field(description="Sale solo de descripciones automáticas de imagen («según una descripción…»)")
    version: Literal["A", "B", "AB"] | None = Field(description="compare: de qué versión habla la afirmación")
    citations: list[AiCitationOut]


class AiTurnUsageOut(BaseModel):
    calls: int
    prompt_tokens: int
    completion_tokens: int
    measured: bool = Field(description="false: el proxy no informó los tokens y van estimados")
    info_requests: int = Field(
        default=0, description="Consultas de la ventana del modelo (/model/info), aparte de las llamadas"
    )


class AiValidationOut(BaseModel):
    removed: int = Field(description="Afirmaciones retiradas (sin cita válida o apoyadas solo en la otra versión)")
    downgraded: int = Field(description="Afirmaciones que pasaron a inferencia")
    retried: bool = Field(description="Hubo un reintento por citas no válidas")


class AiSectionsOut(BaseModel):
    summarized: int
    total: int


class AiPassagesOut(BaseModel):
    sent: int
    total: int


class AiDocumentsDoneOut(BaseModel):
    done: int
    total: int


class AiAnalysisOut(BaseModel):
    """Cobertura de un análisis exhaustivo (F3): documentos y pasajes recorridos frente al total, elementos extraídos y
    documentos fuera por «sin IA externa»."""

    documents: AiDocumentsDoneOut
    passages: AiPassagesOut
    elements: int
    local_only_excluded: int = 0
    whole_scope: bool = False


class AiDiffOut(BaseModel):
    added: list[str]
    removed: list[str]
    changed: list[str]
    unchanged: int


class AiTurnOut(BaseModel):
    """Resultado de un turno con IA (``mode=ai``), generado con IA. ``status``: estado de la respuesta (``complete``
    nunca con avisos de cobertura). ``error_code`` en los turnos ``error`` (``chat_model_incompatible``,
    ``chat_turn_timeout``, ``ai_auth``, ``ai_connection``, ``ai_error``…). ``text``: compuesto en el servidor (texto
    plano). ``warnings``: ``coverage:<motivo>``, ``local_only_removed``, ``context_budget``, ``claims_removed``,
    ``validation_retry``, ``no_passages``, ``summary_budget``, ``no_differences``, ``rerank_unavailable``,
    ``rerank_failed``."""

    status: Literal["complete", "partial", "no_evidence", "needs_clarification"] | None = None
    text: str | None = None
    claims: list[AiClaimOut] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    clarification: str | None = None
    warnings: list[str] = Field(default_factory=list)
    coverage: Literal["complete", "partial"] | None = None
    reasons: list[str] = Field(default_factory=list)
    model: str | None = None
    served_model: str | None = None
    destination: Literal["local", "external"] | None = None
    prompt_version: str | None = None
    usage: AiTurnUsageOut | None = None
    validation: AiValidationOut | None = None
    sections: AiSectionsOut | None = Field(default=None, description="summarize: secciones resumidas / total")
    diff: AiDiffOut | None = Field(default=None, description="compare: diferencias por secciones (por código)")
    sources_supplied: int = Field(default=0, description="Fuentes enviadas al modelo (solo se guardan las citadas)")
    local_only_removed: int = Field(
        default=0, description="Pasajes de carpetas «sin IA externa» que no se enviaron (destino externo)"
    )
    budget_dropped: int = Field(default=0, description="Pasajes que no cupieron en el contexto del modelo")
    passages: AiPassagesOut | None = Field(
        default=None, description="summarize: pasajes del documento enviados al modelo / total"
    )
    other_version_removed: int = Field(
        default=0, description="compare: afirmaciones retiradas por apoyarse solo en la otra versión"
    )
    groups: int | None = Field(default=None, description="summarize: partes en que se repartió el documento")
    analysis: AiAnalysisOut | None = Field(default=None, description="analyze: cobertura del análisis exhaustivo")
    phases_ms: dict[str, int] = Field(default_factory=dict)
    rerank: Literal["bm25", "embeddings"] | None = Field(
        default=None,
        description="Orden de las fuentes (fase 15): `embeddings` (BM25 + embeddings) o `bm25`; sin valor, sin reordenar",
    )
    error_code: str | None = None
    message: str | None = None
    ai_generated: bool = True


class TurnOut(BaseModel):
    """Turno revalidado. ``state``: ``completed``/``partial``/``error`` finales; ``queued``/``running`` (con IA, sigue
    al run ``run_id``: progreso por ``GET /runs/{id}/events``, detener con ``POST /runs/{id}/cancel``); ``cancelled``;
    ``interrupted`` (el worker se cortó: no es una respuesta final); ``restricted`` (depende de documentos que ya no se
    pueden ver: sin resultado ni fuentes). ``result`` depende de la operación (ver la guía); en los turnos con IA,
    ``ai`` lo da tipado."""

    id: int
    seq: int
    client_turn_id: str
    operation: Literal["search", "count", "list", "answer", "summarize", "compare", "analyze"]
    mode: Literal["search", "ai"] = "search"
    request: dict[str, Any]
    result: dict[str, Any] | None
    state: Literal["queued", "running", "completed", "partial", "error", "cancelled", "interrupted", "restricted"]
    run_id: str | None = None
    ai: AiTurnOut | None = Field(default=None, description="Resultado tipado de un turno con IA (null sin IA)")
    generation: str | None
    created_at: datetime
    sources: list[SourceOut]
    scope_changed: bool = Field(description="El ámbito cambió respecto al turno anterior")


class TurnDraftOut(BaseModel):
    """Borrador de la respuesta de un turno con IA mientras se escribe (``chat_ai_stream``; fase 15, iteración 2).

    **Sin verificar**: son las afirmaciones tal como llegan del modelo, antes de comprobar sus citas; pueden cambiar
    o desaparecer. ``claims`` está vacío si el turno no está en curso, si aún no ha llegado texto o si el streaming está
    desactivado. La respuesta buena es la del turno (``GET …/turns``) cuando termina."""

    state: Literal["queued", "running", "completed", "partial", "error", "cancelled", "interrupted"]
    claims: list[str] = Field(default_factory=list, description="Afirmaciones sin verificar, en el orden en que llegan")


class TurnPage(BaseModel):
    items: list[TurnOut]
    total: int


class ListItemOut(BaseModel):
    key: str
    title: str
    folder: str
    path: str
    domain: str | None
    material_type: str | None
    material_type_name: str | None
    is_current: bool | None


class ListItemPage(BaseModel):
    items: list[ListItemOut]
    total: int = Field(description="Total actual del listado (recalculado con la exclusión de ahora)")


class ScopeOptionOut(BaseModel):
    key: str
    label: str
    documents: int


class ScopeAxisOut(BaseModel):
    key: str
    name: str
    values: list[ScopeOptionOut]


class ChatAiOut(BaseModel):
    """Modo IA del chat en el proyecto (sin claves ni URL). ``reason`` si no está disponible: ``not_configured``,
    ``not_classified`` o ``external_not_allowed``."""

    available: bool
    reason: Literal["not_configured", "not_classified", "external_not_allowed"] | None
    model: str | None
    destination: Literal["local", "external"] | None
    max_passages: int = Field(description="Pasajes que se envían como mucho por turno (aviso antes de enviar)")
    stream: bool = Field(
        default=False, description="Las respuestas se ven mientras se escriben, sin verificar (``chat_ai_stream``)"
    )
    local_only_folders: int = Field(description="Carpetas «sin IA externa» del proyecto")
    analysis_enabled: bool = Field(
        default=False, description="Análisis exhaustivo activado (F3, ``chat_analysis_enabled``)"
    )


class ChatScopeOptions(BaseModel):
    """Opciones del ámbito, estado del índice de pasajes y modo IA."""

    has_context: bool
    folders: list[str]
    domains: list[ScopeOptionOut]
    material_types: list[ScopeOptionOut]
    axes: list[ScopeAxisOut]
    index_status: Literal["ready", "missing", "building"]
    indexed_at: datetime | None
    updating: bool
    ai: ChatAiOut


class OutputPages(BaseModel):
    """Páginas de un documento convertido (3.19.0). Una página sin texto puede estar en blanco: no siempre es un fallo."""

    total: int
    without_text: int = Field(description="Sin capa de texto ni texto de OCR")
    unknown: int = Field(description="No se llegaron a procesar: su contenido no está en la conversión")


class OutputAnnotations(BaseModel):
    """Lo que el visor necesita para marcar un documento convertido: descripciones automáticas de imagen (no son
    contenido del documento), secciones y qué páginas faltan."""

    image_descriptions: list[str]
    sections: list[str]
    pages: OutputPages | None = Field(
        default=None, description="Nulo si el documento no tiene páginas o se convirtió antes del formato 2 (3.19.0)"
    )


class AnalysisIn(BaseModel):
    """Análisis exhaustivo (F3): la petición (qué elementos extraer) y el ámbito. ``whole_scope`` recorre todo el ámbito;
    sin él, los documentos con algún término de ``text``."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=QUESTION_MAX)
    scope: ChatScopeIn = Field(default_factory=ChatScopeIn)
    whole_scope: bool = False


class AnalysisCreate(AnalysisIn):
    """Lanzar un análisis ya estimado; ``client_turn_id`` lo hace idempotente, como un turno."""

    client_turn_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class AnalysisDocumentOut(BaseModel):
    output: str
    title: str
    passages: int


class AnalysisEstimateOut(BaseModel):
    """Coste de un análisis, sin IA. ``over``: topes que pasa (``passages``, ``calls``); con alguno, o sin documentos,
    ``can_run`` es falso. ``destination``: adónde sale el texto."""

    can_run: bool
    documents: int
    passages: int
    calls: int
    prompt_tokens: int
    seconds: int
    destination: Literal["local", "external"] | None
    local_only_excluded: int
    truncated: int
    unknown_coverage: int
    over: list[str]
    max_passages: int
    max_calls: int
    items: list[AnalysisDocumentOut] = Field(description="Documentos que se recorrerán (los primeros 200)")
