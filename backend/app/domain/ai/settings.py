"""Configuración de las 2 familias de IA (WB-8.1, ADR-004; doc_organize 2.0, W2).

Desde 2.0 una sola familia, ``litellm``, configura todas las tareas de IA (clasificar, describir, diseñar la taxonomía,
agentes, embeddings y, desde la 3.10, respuestas del chat): URL y clave general obligatorias y, por tarea, modelo, clave
propia, presupuesto y destino (``local``/``external``, ADR-020) opcionales. La
otra familia, ``litellm_usage``, guarda la clave con la que se consulta el gasto.

Precedencia: valor guardado por un admin en ``ai_settings`` > variable ``DOC_ORGANIZE_*`` del entorno (los mismos
nombres que la librería: ``DOC_ORGANIZE_LITELLM_BASE_URL``, ``_VIRTUAL_KEY``, ``_MODEL_<TAREA>``,
``_VIRTUAL_KEY_<TAREA>``). Ninguna otra variable de IA del entorno se lee.

Los campos secretos se guardan cifrados con MultiFernet. Nunca se devuelven, ni se auditan, ni se escriben en un log:
solo se muestra que están configurados y su ``hint``
(«…ab12» o, si miden 4 caracteres o menos, «***»). Un token que no se descifra (porque se retiró la clave con la que se
cifró) cuenta como «sin valor» y se marca ``undecryptable``.

**Destino clasificado** (ADR-020 §1): al guardar ``destination_<tarea>`` se guarda con él la **huella** del modelo que
se clasificó (modelo efectivo, URL del proxy y clave de la tarea, resumidos con SHA-256; fila interna
``destination_<tarea>_fp``, nunca visible). Si después cambia cualquiera de esos valores (en la BD o en las variables
``DOC_ORGANIZE_*``), la huella deja de coincidir y la tarea vuelve a estar **sin clasificar** hasta que un admin
confirme otra vez el destino.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Final, Literal
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import crypto
from app.core.config import Settings
from app.db.models import AiSetting, User
from app.domain.ai.errors import (
    AiFamilyNotFoundError,
    AiNotConfiguredError,
    EncryptionNotConfiguredError,
    InvalidAiSettingError,
)
from app.domain.identity import audit
from app.domain.identity.audit import AuditAction, RequestContext
from app.integrations.doc_organize.ai import (
    DESTINATIONS,
    FAMILIES,
    FAMILIES_BY_KEY,
    OWN_MODEL_TASKS,
    TASKS,
    AiConnection,
    FamilyKey,
    FamilySpec,
    FieldSpec,
    TaskKey,
    default_alias,
)

logger = logging.getLogger(__name__)

Source = Literal["db", "env", "none"]

#: Caracteres finales de un secreto que se muestran (lo justo para reconocerlo, nunca para reconstruirlo).
HINT_SUFFIX: Final = 4
MAX_URL_LENGTH: Final = 2048
MAX_SECRET_LENGTH: Final = 4096
_MODEL_RE: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,127}$")
_CONTROL_RE: Final = re.compile(r"[\x00-\x20\x7f]")
#: Presupuesto de documentos por tarea (mismos límites que ``ai_max_documents_per_run``).
MAX_BUDGET: Final = 100_000


@dataclass(frozen=True)
class FieldView:
    """Estado de un campo. ``value`` solo en los no secretos; ``hint`` solo en los secretos. ``task`` es la tarea del
    campo en la familia ``litellm`` (``None`` = de todas)."""

    name: str
    env_var: str | None
    secret: bool
    required: bool
    source: Source
    value: str | None
    hint: str | None
    undecryptable: bool = False
    task: str | None = None
    stale: bool = False


@dataclass(frozen=True)
class FamilyView:
    key: FamilyKey
    configured: bool
    fields: list[FieldView]


def family_spec(key: str) -> FamilySpec:
    """La familia ``key``.

    Raises:
        AiFamilyNotFoundError: No es una de las 3.
    """
    spec = FAMILIES_BY_KEY.get(key)
    if spec is None:
        raise AiFamilyNotFoundError()
    return spec


def hint(value: str) -> str:
    """«…» y los 4 últimos caracteres; «***» si el valor es tan corto que el sufijo lo revelaría entero."""
    return f"…{value[-HINT_SUFFIX:]}" if len(value) > HINT_SUFFIX else "***"


def _rows(db: Session, family: str | None = None) -> dict[tuple[str, str], AiSetting]:
    query = select(AiSetting)
    if family is not None:
        query = query.where(AiSetting.family == family)
    return {(row.family, row.field): row for row in db.scalars(query)}


def _stored(settings: Settings, row: AiSetting | None) -> tuple[str | None, bool]:
    """Valor guardado de ``row`` (descifrado si es secreto) y si no se pudo descifrar."""
    if row is None:
        return None, False
    if row.ciphertext is None:
        return row.value or None, False
    try:
        return crypto.decrypt(settings, row.ciphertext) or None, False
    except (crypto.EncryptionNotConfiguredError, crypto.UndecryptableError):
        logger.warning("Credencial de IA guardada que no se puede descifrar", extra={"family": row.family})
        return None, True


def _field_view(settings: Settings, spec: FieldSpec, row: AiSetting | None) -> tuple[FieldView, str | None]:
    stored, undecryptable = _stored(settings, row)
    env = (os.environ.get(spec.env_var) or None) if spec.env_var else None
    value = stored or env
    source: Source = "db" if stored else "env" if env else "none"
    view = FieldView(
        name=spec.name,
        env_var=spec.env_var,
        secret=spec.secret,
        required=spec.required,
        source=source,
        value=None if spec.secret else value,
        hint=hint(value) if spec.secret and value else None,
        undecryptable=undecryptable,
        task=spec.task,
    )
    return view, value


def _family_view(settings: Settings, spec: FamilySpec, rows: dict[tuple[str, str], AiSetting]) -> FamilyView:
    views = [_field_view(settings, field, rows.get((spec.key, field.name))) for field in spec.fields]
    configured = all(value for (view, value) in views if view.required)
    values = {view.name: value for view, value in views if value}
    fields = [
        replace(view, stale=_is_stale(values, rows, spec.key, view.task))  # type: ignore[arg-type]
        if view.name.startswith("destination_") and view.value
        else view
        for view, _ in views
    ]
    return FamilyView(key=spec.key, configured=configured, fields=fields)


# --- huella del destino clasificado (ADR-020 §1) ----------------------------------------------------------------------

#: Sufijo de la fila interna con la huella de ``destination_<tarea>``.
FINGERPRINT_SUFFIX: Final = "_fp"


def _fingerprint_field(task: str) -> str:
    return f"destination_{task}{FINGERPRINT_SUFFIX}"


def destination_fingerprint(values: Mapping[str, str], task: TaskKey) -> str:
    """Huella del modelo de ``task`` tal como se usaría ahora: modelo efectivo (el configurado o el alias), URL del
    proxy y clave de la tarea (la propia o la general). Solo 16 caracteres hexadecimales de SHA-256: no revela la clave.
    """
    model = values.get(f"model_{task}") or default_alias(task)
    base_url = (values.get("base_url") or "").rstrip("/")
    key = values.get(f"virtual_key_{task}") or values.get("virtual_key") or ""
    return hashlib.sha256("\x1f".join((model, base_url, key)).encode("utf-8")).hexdigest()[:16]


def _is_stale(values: Mapping[str, str], rows: dict[tuple[str, str], AiSetting], family: str, task: str) -> bool:
    """Si el destino guardado de ``task`` se clasificó con otro modelo, otra URL u otra clave (o sin huella)."""
    row = rows.get((family, _fingerprint_field(task)))
    return row is None or row.value != destination_fingerprint(values, task)  # type: ignore[arg-type]


def classified_destination(db: Session, settings: Settings, task: TaskKey) -> str | None:
    """Destino de ``task`` **si sigue valiendo**: guardado y con la huella del modelo actual. ``None`` = sin clasificar
    (nunca se clasificó o cambió el modelo, la URL o la clave desde entonces)."""
    values = resolve(db, settings, "litellm")
    destination = values.get(f"destination_{task}")
    if destination not in DESTINATIONS:
        return None
    return None if _is_stale(values, _rows(db, "litellm"), "litellm", task) else destination


def list_families(db: Session, settings: Settings) -> list[FamilyView]:
    """Las 3 familias con el estado de cada campo (sin ningún secreto)."""
    rows = _rows(db)
    return [_family_view(settings, spec, rows) for spec in FAMILIES]


def configured_families(db: Session, settings: Settings) -> dict[str, bool]:
    """Familia → si tiene todos sus campos obligatorios (para cualquier usuario: sin valores)."""
    return {view.key: view.configured for view in list_families(db, settings)}


def configured_tasks(db: Session, settings: Settings) -> dict[str, bool]:
    """Tarea de IA → si se puede usar: todas dependen de la familia ``litellm`` (sin modelo, el alias recomendado),
    salvo las de ``OWN_MODEL_TASKS`` (2.2: duplicados por contenido), que además necesitan su propio modelo."""
    configured = configured_families(db, settings).get("litellm", False)
    values = resolve(db, settings, "litellm") if configured else {}
    return {task: configured and (task not in OWN_MODEL_TASKS or bool(values.get(f"model_{task}"))) for task in TASKS}


def require_task(db: Session, settings: Settings, task: TaskKey) -> None:
    """Que la tarea ``task`` se pueda usar (``configured_tasks``).

    Raises:
        AiNotConfiguredError: Falta la familia ``litellm`` o, en las de ``OWN_MODEL_TASKS``, su modelo propio.
    """
    if not configured_tasks(db, settings).get(task, False):
        detail = (
            f"La tarea de IA «{task}» necesita su propio modelo: configúralo en Administración › IA › Configuración."
            if task in OWN_MODEL_TASKS
            else "Configura los modelos de IA en Administración › IA › Configuración."
        )
        raise AiNotConfiguredError(detail)


def resolve(db: Session, settings: Settings, key: FamilyKey) -> dict[str, str]:
    """Valores efectivos de la familia ``key`` (solo los que tienen valor). Uso interno: lleva los secretos."""
    spec = family_spec(key)
    rows = _rows(db, key)
    values: dict[str, str] = {}
    for field in spec.fields:
        _, value = _field_view(settings, field, rows.get((key, field.name)))
        if value:
            values[field.name] = value
    return values


def connection(db: Session, settings: Settings, key: FamilyKey) -> AiConnection:
    """Conexión de la familia ``key`` con los ajustes de timeout, reintentos y presupuesto vigentes.

    Las tareas largas (borrador de manifiesto y agentes) llevan su propio plazo y sus reintentos
    (``ai_draft_timeout_seconds``/``ai_draft_retries``), que doc_organize 2.0.0rc1 aplica por tarea.

    Raises:
        AiNotConfiguredError: Le falta algún campo obligatorio.
    """
    spec = family_spec(key)
    values = resolve(db, settings, key)
    missing = [field.name for field in spec.fields if field.required and field.name not in values]
    if missing:
        raise AiNotConfiguredError(f"Falta configurar {key}: {', '.join(missing)}")
    return AiConnection(
        family=key,
        values=values,
        timeout_s=float(settings.ai_timeout_seconds),
        retries=settings.ai_retries,
        long_timeout_s=float(settings.ai_draft_timeout_seconds),
        long_retries=settings.ai_draft_retries,
        budget=settings.ai_max_documents_per_run,
    )


def require_configured(db: Session, settings: Settings, key: FamilyKey) -> None:
    """Comprueba al encolar que ``key`` está configurada (el job vuelve a resolverla en el subproceso).

    Raises:
        AiNotConfiguredError: Le falta algún campo obligatorio.
    """
    connection(db, settings, key)


def validate_base_url(value: str) -> str:
    """``value`` si es una URL http/https con host, sin credenciales, *query* ni fragmento.

    Raises:
        InvalidAiSettingError: No lo es.
    """
    if len(value) > MAX_URL_LENGTH or _CONTROL_RE.search(value):
        raise InvalidAiSettingError("base_url: URL demasiado larga o con espacios")
    try:
        parts = urlsplit(value)
        port = parts.port  # valida el puerto
    except ValueError:
        raise InvalidAiSettingError("base_url: no es una URL válida") from None
    del port
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise InvalidAiSettingError("base_url: tiene que ser http:// o https:// con un servidor")
    if parts.username is not None or parts.password is not None:
        raise InvalidAiSettingError("base_url: sin usuario ni contraseña en la URL (la clave va aparte)")
    if parts.query or parts.fragment:
        raise InvalidAiSettingError("base_url: sin parámetros ni fragmento")
    return value.rstrip("/")


def validate_changes(spec: FamilySpec, changes: dict[str, str | None]) -> dict[str, str | None]:
    """``changes`` validados con las reglas de cada campo (``None`` o ``""`` = sin valor), sin escribir nada.

    Raises:
        InvalidAiSettingError: Campo ajeno o valor no válido.
    """
    validated: dict[str, str | None] = {}
    for name, raw in changes.items():
        field = spec.field(name)
        if field is None:
            raise InvalidAiSettingError(f"«{name}» no es un campo de {spec.key}")
        text = (raw or "").strip()
        validated[name] = _validate(field, text) if text else None
    return validated


def _validate(spec: FieldSpec, value: str) -> str:
    if spec.name == "base_url":
        return validate_base_url(value)
    if spec.secret:
        if len(value) > MAX_SECRET_LENGTH or _CONTROL_RE.search(value):
            raise InvalidAiSettingError(f"{spec.name}: demasiado largo o con espacios")
        return value
    if spec.name.startswith("model") and not _MODEL_RE.fullmatch(value):
        raise InvalidAiSettingError(f"{spec.name}: alias de modelo no válido")
    if spec.name.startswith("destination_"):
        if value not in DESTINATIONS:
            raise InvalidAiSettingError(f"{spec.name}: «local» o «external» (vacío = sin clasificar)")
        return value
    if spec.name.startswith("budget_"):
        if not value.isdigit() or not 1 <= int(value) <= MAX_BUDGET:
            raise InvalidAiSettingError(f"{spec.name}: número de documentos entre 1 y {MAX_BUDGET}")
        return str(int(value))
    return value


def update_family(
    db: Session,
    key: str,
    changes: dict[str, str | None],
    *,
    settings: Settings,
    actor: User,
    ctx: RequestContext,
) -> FamilyView:
    """Guarda o borra campos de la familia ``key`` (ausente = no se toca; ``None`` o ``""`` = borrar) y lo audita.

    Se valida todo antes de escribir nada. En la auditoría van los nombres de los campos y, solo para los no secretos,
    el valor anterior y el nuevo.

    Raises:
        AiFamilyNotFoundError: Familia desconocida.
        InvalidAiSettingError: Campo ajeno o valor no válido.
        EncryptionNotConfiguredError: Hay que cifrar un secreto y no hay ``DOW_FERNET_KEYS``.
    """
    spec = family_spec(key)
    validated = validate_changes(spec, changes)
    specs = {field.name: field for field in spec.fields}
    if any(value and specs[name].secret for name, value in validated.items()) and not crypto.is_configured(settings):
        raise EncryptionNotConfiguredError("Define DOW_FERNET_KEYS para guardar credenciales")

    rows = _rows(db, key)
    changed: list[str] = []
    cleared: list[str] = []
    values: dict[str, list[str | None]] = {}
    for name, value in validated.items():
        field = specs[name]
        row = rows.get((key, name))
        old, _ = _stored(settings, row)
        if value is None:
            if row is not None:
                db.delete(row)
                cleared.append(name)
            continue
        if old == value:
            continue
        if row is None:
            row = AiSetting(family=key, field=name)
            db.add(row)
        row.value = None if field.secret else value
        row.ciphertext = crypto.encrypt(settings, value) if field.secret else None
        row.updated_by = actor.id
        changed.append(name)
        if not field.secret:
            values[name] = [old, value]
    db.flush()
    classified, stale = _refresh_fingerprints(db, settings, spec, validated) if key == "litellm" else ([], [])
    if changed or cleared or classified:
        details: dict[str, object] = {"changed": changed, "cleared": cleared, "values": values}
        if classified:
            details["classified"] = classified
        if stale:
            details["stale_destinations"] = stale
        audit.record(
            db,
            action=AuditAction.AI_SETTINGS_UPDATE,
            ctx=ctx,
            actor_id=actor.id,
            target_type="ai_settings",
            target_id=key,
            details=details,
        )
    db.commit()
    return _family_view(settings, spec, _rows(db, key))


def _refresh_fingerprints(
    db: Session, settings: Settings, spec: FamilySpec, validated: dict[str, str | None]
) -> tuple[list[str], list[str]]:
    """Guarda la huella de los destinos que el admin acaba de guardar (aunque repita el valor: así confirma el destino
    del modelo actual) y borra la de los que quitó. Devuelve las tareas (re)clasificadas y las que quedan sin clasificar
    porque este cambio alteró su modelo, su URL o su clave."""
    rows = _rows(db, spec.key)
    values = resolve(db, settings, spec.key)
    classified: list[str] = []
    stale: list[str] = []
    for task in TASKS:
        field = _fingerprint_field(task)
        row = rows.get((spec.key, field))
        if not values.get(f"destination_{task}"):
            if row is not None:
                db.delete(row)
            continue
        expected = destination_fingerprint(values, task)
        if f"destination_{task}" in validated:
            if row is None:
                row = AiSetting(family=spec.key, field=field)
                db.add(row)
            if row.value != expected:
                row.value, row.ciphertext = expected, None
                classified.append(task)
        elif row is None or row.value != expected:
            stale.append(task)
    db.flush()
    return classified, stale


@dataclass(frozen=True)
class RotateResult:
    rotated: int
    failed: int


def rotate_all(db: Session, settings: Settings) -> RotateResult:
    """Vuelve a cifrar con la primera clave todos los secretos guardados (``python -m app.cli rotate-secrets``).

    Un token que no descifra ninguna clave se deja como está y se cuenta en ``failed``.

    Raises:
        crypto.EncryptionNotConfiguredError: No hay claves.
    """
    crypto.cipher(settings)
    rotated = failed = 0
    for row in db.scalars(select(AiSetting).where(AiSetting.ciphertext.is_not(None))):
        try:
            row.ciphertext = crypto.rotate(settings, row.ciphertext or "")
        except crypto.UndecryptableError:
            failed += 1
            continue
        rotated += 1
    db.commit()
    return RotateResult(rotated=rotated, failed=failed)
