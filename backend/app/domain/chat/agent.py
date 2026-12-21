"""Modo agente de las preguntas (F2): fuentes numeradas por el servidor y la herramienta ``buscar_pasajes``.

Sin IA ni red: el agente lo ejecuta la capa de integración (``agent_generate``). Aquí está lo que decide qué ve el
modelo, que es lo que protege el turno de la inyección desde los documentos:

- Las fuentes las numera el servidor (``S1``…): la semilla es la búsqueda de siempre y cada búsqueda añade las suyas a
  continuación. El modelo solo puede citar ids que existen; las citas se validan después contra estas mismas fuentes.
- La herramienta solo lee, y busca con la función que le da el turno (el ámbito ya autorizado y el filtro «sin IA
  externa»), que se vuelve a comprobar en cada llamada.
- Los pasajes ya vistos no vuelven: se dice «ya en S3».
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Final

from app.domain.chat import answer as compose
from app.domain.chat.answer import ContextSource
from app.domain.passages.query import RetrievedPassage

PROMPT_VERSION: Final = "answer_agent_v1"
SEARCH_TOOL: Final = "buscar_pasajes"
#: Caracteres de una consulta del agente como mucho.
MAX_QUERY_CHARS: Final = 200

SEARCH_PARAMETERS: Final[dict[str, Any]] = {
    "type": "object",
    "properties": {
        "consulta": {
            "type": "string",
            "description": "Palabras clave para el buscador léxico (no una frase).",
            "minLength": 1,
            "maxLength": MAX_QUERY_CHARS,
        },
        "documento": {
            "type": "string",
            "description": "Opcional: parte del título de un documento para buscar solo en él.",
            "maxLength": MAX_QUERY_CHARS,
        },
    },
    "required": ["consulta"],
    "additionalProperties": False,
}

SEARCH_DESCRIPTION: Final = (
    "Busca en los documentos del ámbito de la conversación más pasajes para la pregunta. Devuelve fuentes nuevas, ya "
    "numeradas, que puedes citar como las demás."
)

Search = Callable[[str], list[RetrievedPassage]]
"""Búsqueda del turno: consulta → pasajes, más relevantes primero (ámbito y filtros ya aplicados)."""


def _key(passage: RetrievedPassage) -> tuple[str, str]:
    return passage.output, passage.passage_id


@dataclass
class Sources:
    """Fuentes del turno en modo agente, en el orden en que se numeraron.

    Attributes:
        budget_tokens: Tokens estimados de cada búsqueda como mucho (lo que añade a la conversación).
        per_search: Pasajes nuevos por búsqueda como mucho.
        redact: Redacción de credenciales, la misma que la de las fuentes de la semilla.
    """

    budget_tokens: int
    per_search: int
    redact: Callable[[str], str]
    items: list[ContextSource] = field(default_factory=list)
    searches: int = 0
    _ids: dict[tuple[str, str], str] = field(default_factory=dict)

    @classmethod
    def seeded(cls, seed: Iterable[ContextSource], **kwargs: Any) -> Sources:
        sources = cls(**kwargs)
        for source in seed:
            sources.items.append(source)
            sources._ids[_key(source.passage)] = source.source_id
        return sources

    def add(self, passages: Sequence[RetrievedPassage]) -> tuple[list[ContextSource], list[str]]:
        """Numera los pasajes que no estaban (hasta ``per_search`` y ``budget_tokens``); devuelve los nuevos y los ids
        de los que ya estaban."""
        repeated = [self._ids[_key(p)] for p in passages if _key(p) in self._ids]
        fresh = [p for p in passages if _key(p) not in self._ids]
        selection = compose.select_sources(
            fresh,
            budget_tokens=self.budget_tokens,
            max_passages=self.per_search,
            redact=self.redact,
            start=len(self.items) + 1,
        )
        for source in selection.sources:
            self.items.append(source)
            self._ids[_key(source.passage)] = source.source_id
        return selection.sources, list(dict.fromkeys(repeated))


def search_reply(new: Sequence[ContextSource], repeated: Sequence[str]) -> str:
    """Lo que vuelve al modelo tras una búsqueda: las fuentes nuevas como datos y las que ya tenía, por su id."""
    parts: list[str] = []
    if new:
        parts.append(f"Fuentes nuevas:\n\n{compose.sources_block(new)}")
    if repeated:
        parts.append("Ya tenías estas fuentes, que también salen: " + ", ".join(repeated) + ".")
    if not parts:
        parts.append("Sin resultados nuevos: prueba con otras palabras o da la respuesta final.")
    return "\n\n".join(parts)


def search_handler(
    sources: Sources, search: Search, before: Callable[[], None] | None = None
) -> Callable[[dict[str, Any]], str]:
    """La función de la herramienta ``buscar_pasajes``: valida los argumentos, comprueba el turno con ``before`` (lanza
    si ya no está autorizado o se canceló) y busca.

    Raises:
        ValueError: Argumentos no válidos (vuelve al modelo como error de la herramienta).
    """

    def _handle(arguments: dict[str, Any]) -> str:
        query = arguments.get("consulta")
        document = arguments.get("documento")
        if not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY_CHARS:
            raise ValueError("«consulta» debe ser un texto de 1 a 200 caracteres")
        if document is not None and (not isinstance(document, str) or len(document) > MAX_QUERY_CHARS):
            raise ValueError("«documento» debe ser un texto de 200 caracteres como mucho")
        if before is not None:
            before()
        sources.searches += 1
        passages = search(query.strip())
        if isinstance(document, str) and document.strip():
            wanted = document.strip().casefold()
            passages = [p for p in passages if wanted in p.title.casefold()]
        new, repeated = sources.add(passages)
        return search_reply(new, repeated)

    return _handle


def messages(
    question: str,
    seed: Sequence[ContextSource],
    *,
    history: Sequence[str] = (),
    instructions: str | None = None,
) -> list[dict[str, str]]:
    """Mensajes iniciales del agente: los de una pregunta normal con el prompt del modo agente."""
    return compose.messages_for(
        "answer", request=question, sources=seed, history=history, instructions=instructions, version=PROMPT_VERSION
    )
