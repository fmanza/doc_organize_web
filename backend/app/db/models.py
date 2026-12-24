"""Modelos SQLAlchemy de ``config.db``.

Fase 1: identidad (``tenants``, ``users``, ``sessions``, ``audit_log``). Fase 2: ``locations`` y ``app_settings``.
Fase 3: ``projects``, ``project_members``, ``runs``, ``run_events``, ``artifacts``, ``workers`` y ``periodic_tasks``.
Fase 4: ``scanned_folders`` y ``scan_errors``. Fase 6: ``duplicate_groups``. Fase 7: ``taxonomy_templates``,
``project_contexts`` y ``context_documents``.
Solo tipos portables (D8): las fechas se guardan en UTC con ``UTCDateTime``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Final, Literal

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
    false,
    text,
    true,
)
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.json_shapes import AxisSummary, DecisionIssueSummary, DomainSummary, ProvenanceSummary, VersionGroupSummary

#: Tenant inicial (ADR-003, ADR-013): lo crea la migración ``0002``. Desde la Fase 9 puede haber más.
DEFAULT_TENANT_ID: Final = 1
DEFAULT_TENANT_SLUG: Final = "default"


def utcnow() -> datetime:
    """Instante actual en UTC con zona."""
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator[datetime]):
    """Fecha en UTC: SQLite la guarda sin zona y se devuelve siempre con ``tzinfo=UTC``."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Se esperaba una fecha con zona horaria")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return None if value is None else value.replace(tzinfo=UTC)


class Tenant(Base):
    """Organización aislada (Fase 9, ADR-013): sus usuarios, proyectos, ubicaciones, plantillas, roles y auditoría."""

    __tablename__ = "tenants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class TenantRole(Base):
    """Rol de un tenant con permisos de administración (Fase 9). ``builtin`` marca los roles base (``admin``,
    ``user``), que no se borran ni cambian de permisos. ``permissions`` lleva claves de
    ``app/domain/tenancy/permissions.py``."""

    __tablename__ = "roles"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_roles_tenant_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(64))
    builtin: Mapped[str | None] = mapped_column(String(16), default=None)
    permissions: Mapped[list[str]] = mapped_column(JSON, default=list)
    #: Sin FK: ``users.role_id`` ya apunta aquí y un ciclo de claves complicaría la migración.
    created_by: Mapped[int | None] = mapped_column(Integer, default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class User(Base):
    """Usuario de la aplicación. Se desactiva («bloquear») o, desde la 2.7, se borra si no deja nada huérfano (ADR-016):
    la auditoría conserva su nombre en ``audit_log.actor_name``.

    ``username`` es único en toda la instancia (decisión de la Fase 9). Pertenece a un tenant y tiene un rol de ese
    tenant. ``is_instance_admin`` da lo que es del servidor y deja actuar en cualquier tenant (``acting_tenant_id``).
    """

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True, default=DEFAULT_TENANT_ID)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(String(128))
    password_hash: Mapped[str] = mapped_column(String(255))
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), index=True)
    is_instance_admin: Mapped[bool] = mapped_column(default=False)
    is_active: Mapped[bool] = mapped_column(default=True)
    #: Tema de la interfaz elegido por el usuario (2.3): ``auto`` (el del sistema), ``light`` o ``dark``.
    color_scheme: Mapped[str] = mapped_column(String(8), default="auto", server_default="auto")
    #: Idioma de la interfaz elegido por el usuario (2.6): ``es`` (por defecto) o ``en``.
    language: Mapped[str] = mapped_column(String(5), default="es", server_default="es")
    failed_attempts: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime(), default=None)
    password_changed_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)

    sessions: Mapped[list[UserSession]] = relationship(back_populates="user", passive_deletes=True)
    role: Mapped[TenantRole] = relationship(lazy="joined")
    tenant: Mapped[Tenant] = relationship(lazy="joined")

    def act_in(self, tenant_id: int | None) -> None:
        """Fija el tenant en el que actúa en esta petición (lo hace la dependencia de sesión; no se guarda en la BD)."""
        self.__dict__["_acting_tenant_id"] = tenant_id

    @property
    def acting_tenant_id(self) -> int | None:
        """Tenant elegido con el selector en esta petición, o ``None``."""
        value = self.__dict__.get("_acting_tenant_id")
        return value if isinstance(value, int) else None

    @property
    def scope_tenant_id(self) -> int:
        """Tenant de las consultas de esta petición (ADR-013)."""
        if self.is_instance_admin and self.acting_tenant_id is not None:
            return self.acting_tenant_id
        return self.tenant_id

    @property
    def permissions(self) -> list[str]:
        """Permisos en el tenant activo: todos para un admin de instancia; si no, los de su rol."""
        from app.domain.tenancy.permissions import PERMISSIONS, normalize

        granted = PERMISSIONS if self.is_instance_admin else normalize(self.role.permissions or [])
        return [str(p) for p in granted]

    def can(self, permission: str) -> bool:
        """Si tiene ``permission`` en el tenant activo."""
        return permission in self.permissions


class UserSession(Base):
    """Sesión de servidor. Solo se guarda el SHA-256 del token; el token viaja en la cookie de sesión."""

    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    ip: Mapped[str | None] = mapped_column(String(64), default=None)
    user_agent: Mapped[str | None] = mapped_column(String(255), default=None)
    #: Tenant elegido con el selector (solo admins de instancia; ``None`` = el suyo).
    acting_tenant_id: Mapped[int | None] = mapped_column(ForeignKey("tenants.id", ondelete="SET NULL"), default=None)

    user: Mapped[User] = relationship(back_populates="sessions")


class AuditEntry(Base):
    """Evento de auditoría. ``details`` nunca contiene secretos."""

    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_log_ts", "ts"), Index("ix_audit_log_action", "action"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True, default=DEFAULT_TENANT_ID)
    ts: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    #: Nombre de usuario del actor al registrar el evento (2.7, ADR-016): se conserva si el usuario se borra.
    actor_name: Mapped[str | None] = mapped_column(String(64), default=None)
    action: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(16), default="success")
    target_type: Mapped[str | None] = mapped_column(String(32), default=None)
    target_id: Mapped[str | None] = mapped_column(String(64), default=None)
    ip: Mapped[str | None] = mapped_column(String(64), default=None)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)

    actor: Mapped[User | None] = relationship(lazy="joined")

    @property
    def actor_username(self) -> str | None:
        """Usuario que hizo la acción, si lo hay (su nombre guardado si ya se borró)."""
        return self.actor.username if self.actor else self.actor_name


LocationKind = Literal["local", "network"]
LocationUsage = Literal["source", "destination", "both"]
LocationAccess = Literal["ro", "rw"]
LocationStatus = Literal["unknown", "ok", "degraded", "unavailable"]


class Location(Base):
    """Carpeta raíz registrada por un admin bajo ``DOW_LOCATIONS_ROOT`` (ADR-007).

    ``container_path`` es la ruta resuelta dentro del contenedor y no cambia tras crearla; ``display_path`` es solo
    texto para el usuario y nunca se usa para acceder. El estado lo escribe el último sondeo.
    """

    __tablename__ = "locations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_locations_tenant_name"),
        CheckConstraint("kind IN ('local', 'network')", name="kind"),
        CheckConstraint("usage IN ('source', 'destination', 'both')", name="usage"),
        CheckConstraint("access IN ('ro', 'rw')", name="access"),
        CheckConstraint("status IN ('unknown', 'ok', 'degraded', 'unavailable')", name="status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True, default=DEFAULT_TENANT_ID)
    name: Mapped[str] = mapped_column(String(128))
    container_path: Mapped[str] = mapped_column(String(1024), unique=True)
    display_path: Mapped[str | None] = mapped_column(String(1024), default=None)
    kind: Mapped[str] = mapped_column(String(16))
    usage: Mapped[str] = mapped_column(String(16))
    access: Mapped[str] = mapped_column(String(8))
    visibility: Mapped[str] = mapped_column(String(16), default="global")
    status: Mapped[str] = mapped_column(String(16), default="unknown")
    status_reasons: Mapped[list[str] | None] = mapped_column(JSON, default=None)
    latency_ms: Mapped[float | None] = mapped_column(Float, default=None)
    free_bytes: Mapped[int | None] = mapped_column(BigInteger, default=None)
    writable: Mapped[bool | None] = mapped_column(default=None)
    #: Admite subidas desde el navegador (web 3.17): solo con ``access = rw`` y si lo activa un administrador.
    uploads_allowed: Mapped[bool] = mapped_column(default=False, server_default=false())
    probed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), default=None)
    #: Patrones ``fnmatch`` de nombres que no escanea ningún proyecto de esta ubicación de origen (1.4.0).
    ignore_patterns: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class AppSetting(Base):
    """Ajuste que un admin cambia desde la web (ADR-012); sin fila, vale la variable ``DOW_*``.

    Solo admite las claves de ``app/domain/settings/service.py`` (no es un almacén genérico ni guarda secretos).
    """

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class AiSetting(Base):
    """Campo de una familia de IA guardado por un admin (Fase 8, ADR-004); sin fila, vale ``DOC_ORGANIZE_*``.

    Desde doc_organize 2.0 (migración ``0016``) las familias son ``litellm`` (todas las tareas: URL y clave generales y,
    por tarea, ``model_<tarea>``, ``virtual_key_<tarea>`` y ``budget_<tarea>``) y ``litellm_usage``.

    De instancia (como en la web integrada): los tenants llegan en la Fase 9. Un campo secreto solo se guarda cifrado
    con MultiFernet en ``ciphertext``; uno no secreto, en claro en ``value``. Nunca los dos.
    """

    __tablename__ = "ai_settings"
    __table_args__ = (CheckConstraint("(value IS NULL) <> (ciphertext IS NULL)", name="one_value"),)

    family: Mapped[str] = mapped_column(String(64), primary_key=True)
    field: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[str | None] = mapped_column(Text, default=None)
    ciphertext: Mapped[str | None] = mapped_column(Text, default=None)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


ProjectStatus = Literal["active", "deleted"]
MemberRole = Literal["owner", "editor", "viewer"]
MEMBER_ROLES: tuple[MemberRole, ...] = ("owner", "editor", "viewer")


class Project(Base):
    """Proyecto: lee de una ubicación origen y escribe sus salidas en una carpeta propia de una ubicación destino.

    Las rutas se guardan **relativas** a su ubicación (``source_subpaths``, ``destination_subpath``) y se vuelven a
    resolver en cada uso. El estado de doc_organize vive en ``DOW_DATA_DIR/projects/<id>`` (ADR-005). Borrar un proyecto
    es lógico (``status = deleted``): sus runs y la auditoría siguen apuntando a él, y suelta sus ubicaciones (2.3.1).
    """

    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'deleted')", name="status"),
        CheckConstraint("context_versions IN ('all', 'mark', 'current_only')", name="context_versions"),
        CheckConstraint("keyword_match IN ('substring', 'word')", name="keyword_match"),
        # 2.3.1 (migración ``0029``): solo un proyecto borrado puede quedarse sin ubicaciones.
        CheckConstraint(
            "status = 'deleted' OR (source_location_id IS NOT NULL AND destination_location_id IS NOT NULL)",
            name="locations",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True, default=DEFAULT_TENANT_ID)
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str | None] = mapped_column(String(1024), default=None)
    #: Ubicaciones de origen y destino. Al borrar el proyecto quedan a ``NULL`` (2.3.1, migración ``0029``) para que la
    #: ubicación se pueda eliminar; el tipo sigue sin ``None`` porque solo se leen en proyectos activos (``get_access``
    #: sin ``include_deleted``, ``require_project`` en el worker) y el CHECK ``locations`` lo garantiza en la BD.
    source_location_id: Mapped[int] = mapped_column(
        ForeignKey("locations.id", ondelete="RESTRICT"), index=True, nullable=True
    )
    source_subpaths: Mapped[list[str]] = mapped_column(JSON)
    destination_location_id: Mapped[int] = mapped_column(
        ForeignKey("locations.id", ondelete="RESTRICT"), index=True, nullable=True
    )
    destination_subpath: Mapped[str] = mapped_column(String(4096))
    #: Guardar la cuenta propietaria de cada fichero al escanear (1.5.0, ``ScanOptions.capture_owner``): dato personal,
    #: solo lo activa el ``owner`` y es fijo por proyecto para que un escaneo no lo borre por olvidar la opción.
    capture_owner: Mapped[bool] = mapped_column(default=False, server_default=false())
    #: Las salidas conservan la extensión del original (``acta.pdf.md``; 3.19.0, migración ``3011``). Es lo que se quiere:
    #: con qué nombre están las que hay en disco lo dice cada carpeta (``app.domain.scan.state.extension_in_output``).
    extension_in_output: Mapped[bool] = mapped_column(default=False, server_default=false())
    #: Exclusiones del proyecto (web 2.7, migración ``0033``, ADR-017): rutas relativas a la ubicación de origen y
    #: patrones de nombre que valen para todas sus carpetas, y el preset de carpetas de sistema (``SYSTEM_PATTERNS``).
    #: Se suman a las de cada carpeta guardada y a los patrones de la ubicación en escaneo, duplicados y contexto.
    excluded_paths: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    ignore_patterns: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    exclude_system_folders: Mapped[bool] = mapped_column(default=False, server_default=false())
    #: doc_organize 2.0 (migración ``0017``): redactar credenciales de lo que sale hacia la IA (D7), qué hacer con las
    #: versiones de un documento al construir el contexto (D8: ``mark`` en la web) y sub-fase semántica (D13, opt-in).
    ai_redact_credentials: Mapped[bool] = mapped_column(default=True, server_default=true())
    context_versions: Mapped[str] = mapped_column(String(16), default="mark", server_default="mark")
    #: Agrupar versiones aunque cambie el formato (web 2.5.0, migración ``0030``; doc_organize 2.5.0
    #: ``build(version_across_extensions=)``). Desactivado: dos ficheros en otro formato pueden no ser el mismo documento.
    context_versions_across_extensions: Mapped[bool] = mapped_column(default=False, server_default=false())
    #: Cómo buscan las reglas las palabras clave de los ejes que organizan (3.20.0, migración ``3012``; doc_organize
    #: 4.1.0 ``build(keyword_match=)``). ``word`` solo si lo elige el ``owner``: cambia cómo se clasifica.
    keyword_match: Mapped[Literal["substring", "word"]] = mapped_column(
        String(16), default="substring", server_default="substring"
    )
    context_semantic: Mapped[bool] = mapped_column(default=False, server_default=false())
    #: Similitud mínima de la sub-fase semántica (W6, migración ``0021``; ``semantic_threshold`` de la librería).
    context_semantic_threshold: Mapped[float] = mapped_column(Float, default=0.75, server_default="0.75")
    #: Destino de la IA del chat (ADR-020, migración ``3004``): si el proyecto admite modelos clasificados ``external``
    #: (solo lo cambia un admin de instancia; por defecto no) y las carpetas «sin IA externa» que marca el ``owner``
    #: (rutas relativas a la ubicación de origen, validadas como las exclusiones de ADR-017).
    ai_external_allowed: Mapped[bool] = mapped_column(default=False, server_default=false())
    ai_local_only_folders: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), default=None)

    source_location: Mapped[Location] = relationship(foreign_keys=[source_location_id], lazy="joined")
    destination_location: Mapped[Location] = relationship(foreign_keys=[destination_location_id], lazy="joined")
    members: Mapped[list[ProjectMember]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )


class ProjectMember(Base):
    """Usuario con acceso a un proyecto: ``owner`` lo gestiona, ``editor`` lanza runs y ``viewer`` solo consulta."""

    __tablename__ = "project_members"
    __table_args__ = (CheckConstraint("role IN ('owner', 'editor', 'viewer')", name="role"),)

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    role: Mapped[str] = mapped_column(String(16))
    added_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    added_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    project: Mapped[Project] = relationship(back_populates="members")
    user: Mapped[User] = relationship(foreign_keys=[user_id], lazy="joined")


RunStatus = Literal["queued", "running", "succeeded", "failed", "cancelled"]
#: ``chat`` (fase 13, migración ``3004``): turnos del chat con IA en un ``worker-chat`` sin Docling.
RunQueue = Literal["cpu", "gpu", "chat", "analysis"]
ACTIVE_RUN_STATUSES: tuple[RunStatus, ...] = ("queued", "running")
FINISHED_RUN_STATUSES: tuple[RunStatus, ...] = ("succeeded", "failed", "cancelled")


class Run(Base):
    """Ejecución encolada (ADR-002): la API la crea, un worker la reclama y su subproceso la ejecuta.

    ``params`` y ``result`` nunca contienen secretos ni rutas del contenedor. El índice único parcial
    ``uq_runs_project_write`` garantiza en la BD una sola operación de escritura activa por proyecto.
    """

    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')", name="status"),
        CheckConstraint("queue IN ('cpu', 'gpu', 'chat', 'analysis')", name="queue"),
        Index("ix_runs_claim", "status", "queue", "created_at"),
        Index("ix_runs_project_created", "project_id", "created_at"),
        Index(
            "uq_runs_project_write",
            "project_id",
            unique=True,
            sqlite_where=text("is_write AND status IN ('queued', 'running')"),
            postgresql_where=text("is_write AND status IN ('queued', 'running')"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), default=None)
    operation: Mapped[str] = mapped_column(String(32))
    queue: Mapped[str] = mapped_column(String(8), default="cpu")
    status: Mapped[str] = mapped_column(String(16), default="queued")
    is_write: Mapped[bool] = mapped_column(default=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    progress: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    error_code: Mapped[str | None] = mapped_column(String(64), default=None)
    error_message: Mapped[str | None] = mapped_column(String(1024), default=None)
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    #: Por qué se pidió parar: ``user`` (cancelación) o ``timeout`` (el worker agota el tiempo y pide una parada
    #: ordenada antes de terminar el subproceso, para que la operación guarde lo hecho).
    cancel_reason: Mapped[str | None] = mapped_column(String(16), default=None)
    #: Fase crítica (borrar, mover): el worker no termina el subproceso por una cancelación, solo por el timeout.
    uninterruptible: Mapped[bool] = mapped_column(default=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    worker_id: Mapped[str | None] = mapped_column(String(128), default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), default=None)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), default=None)
    heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), default=None)
    workspace_purged_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), default=None)

    creator: Mapped[User | None] = relationship(lazy="joined")
    artifacts: Mapped[list[Artifact]] = relationship(
        back_populates="run", cascade="all, delete-orphan", passive_deletes=True, order_by="Artifact.id"
    )

    @property
    def created_by_username(self) -> str | None:
        """Usuario que lanzó el run, si lo hay."""
        return self.creator.username if self.creator else None


class RunEvent(Base):
    """Evento de un run, fuente del SSE: ``seq`` es el ``id`` del evento y permite reanudar con ``Last-Event-ID``."""

    __tablename__ = "run_events"

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    ts: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    type: Mapped[str] = mapped_column(String(16))
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


ArtifactKind = Literal["log", "output", "report"]


class Artifact(Base):
    """Fichero que deja un run en su carpeta del workspace; se descarga solo por id (ADR-005)."""

    __tablename__ = "artifacts"
    __table_args__ = (CheckConstraint("kind IN ('log', 'output', 'report')", name="kind"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(16))
    rel_path: Mapped[str] = mapped_column(String(1024))
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    content_type: Mapped[str] = mapped_column(String(128))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    run: Mapped[Run] = relationship(back_populates="artifacts")


class Worker(Base):
    """Proceso worker vivo o reciente: colas que atiende, latido y capacidades de su contenedor (pendiente de F2)."""

    __tablename__ = "workers"

    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    queues: Mapped[list[str]] = mapped_column(JSON)
    version: Mapped[str] = mapped_column(String(32))
    doc_organize_version: Mapped[str | None] = mapped_column(String(32), default=None)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    heartbeat_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    capabilities: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    capabilities_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), default=None)
    refresh_requested: Mapped[bool] = mapped_column(default=False)
    #: Memoria del contenedor (cgroup), OOM y tramos del escaneo, del último latido (Fase 10).
    resources: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)


class PeriodicTask(Base):
    """Marca de la última ejecución de una tarea periódica del worker; con varios workers solo uno la reclama."""

    __tablename__ = "periodic_tasks"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), default=None)
    claimed_by: Mapped[str | None] = mapped_column(String(128), default=None)


class ScannedFolder(Base):
    """Estado de una carpeta de origen del proyecto (``projects.source_subpaths``) en los escaneos (Fase 4).

    Sustituye a ``ScannedFoldersStore`` (JSON) de la web integrada. ``used`` es permanente: la carpeta ya se escaneó
    alguna vez, así que tiene salidas en el destino.
    """

    __tablename__ = "scanned_folders"

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    subpath: Mapped[str] = mapped_column(String(4096), primary_key=True)
    used: Mapped[bool] = mapped_column(default=False)
    added_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    added_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    last_scanned_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), default=None)
    last_run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"), default=None)
    #: Subcarpetas que el escaneo no recorre (1.4.0), relativas a esta carpeta y tal como las da el resolvedor.
    excluded_subpaths: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")


class ScanError(Base):
    """Documento que no se pudo convertir en un run ``scan`` (``ScanErrorReport`` de doc_organize).

    ``path`` es relativa a la ubicación de origen y ``message`` ya está saneado (sin rutas del contenedor).
    """

    __tablename__ = "scan_errors"
    __table_args__ = (Index("ix_scan_errors_project_run", "project_id", "run_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    path: Mapped[str] = mapped_column(String(4096))
    message: Mapped[str] = mapped_column(String(2000))
    retry_count: Mapped[int] = mapped_column(Integer, default=1)
    capped: Mapped[bool] = mapped_column(default=False)


class DuplicateGroupRow(Base):
    """Grupo de duplicados de un run ``dedup_preview`` (``DuplicateGroup`` de doc_organize, Fase 6).

    ``members`` lleva rutas relativas a la ubicación de origen (``folder`` + ``path``), tamaño, fecha, hash y si es el
    canónico (el que doc_organize conserva por defecto). Se borra con el run.
    """

    __tablename__ = "duplicate_groups"
    __table_args__ = (Index("ix_duplicate_groups_run_reason_position", "run_id", "reason", "position"),)

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    group_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    reason: Mapped[str] = mapped_column(String(32))
    position: Mapped[int] = mapped_column(Integer)
    member_count: Mapped[int] = mapped_column(Integer)
    members: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    #: Web 2.2 (migración ``0027``): solo en los grupos por contenido; similitud semántica y de texto (la menor entre
    #: sus miembros) y si alguno está contenido en otro.
    similarity: Mapped[float | None] = mapped_column(Float, default=None)
    lexical_similarity: Mapped[float | None] = mapped_column(Float, default=None)
    contained: Mapped[bool] = mapped_column(default=False, server_default=false())


class TaxonomyTemplate(Base):
    """Plantilla de taxonomía personalizada (Fase 7): Markdown con front matter que valida doc_organize.

    Las plantillas incluidas en doc_organize no se copian aquí: se leen de la librería y sus nombres no se pueden usar
    (decisión C2 del mantenedor). ``title`` y ``description`` repiten los del front matter para listar sin parsear.
    """

    __tablename__ = "taxonomy_templates"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_taxonomy_templates_tenant_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True, default=DEFAULT_TENANT_ID)
    name: Mapped[str] = mapped_column(String(64))
    title: Mapped[str | None] = mapped_column(String(256), default=None)
    description: Mapped[str | None] = mapped_column(String(1024), default=None)
    markdown: Mapped[str] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class ProjectContext(Base):
    """Resumen del último contexto construido del proyecto (Fase 7, decisión C3).

    Proyección de ``context.json`` (que vive en el destino) que escribe el run ``context_build`` al terminar y borra
    ``context_delete``: la API lista y pagina sin leer la ubicación de red en cada petición. ``domains`` lleva, por
    dominio, ``slug``, ``name``, ``description``, ``status`` y ``documents``.
    """

    __tablename__ = "project_contexts"

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    output_folder_name: Mapped[str] = mapped_column(String(255))
    catalog_kind: Mapped[str] = mapped_column(String(16))
    taxonomy_template_name: Mapped[str | None] = mapped_column(String(64), default=None)
    documents_count: Mapped[int] = mapped_column(Integer, default=0)
    unclassified_count: Mapped[int] = mapped_column(Integer, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, default=0)
    site_built: Mapped[bool] = mapped_column(default=False)
    #: Se construyó con la Sub-fase B (IA, Fase 8).
    ai_classification: Mapped[bool] = mapped_column(default=False)
    #: Trazabilidad (1.5.0): versión de doc_organize y modelos de IA de la construcción; nulos en contextos anteriores.
    built_with_version: Mapped[str | None] = mapped_column(String(128), default=None)
    ai_classification_model: Mapped[str | None] = mapped_column(String(128), default=None)
    ai_enrichment_model: Mapped[str | None] = mapped_column(String(128), default=None)
    domains: Mapped[list[DomainSummary]] = mapped_column(JSON)
    #: Ejes del contexto (doc_organize 2.0, ``Context.taxonomy_axes``): ``key``, ``name``, ``description``,
    #: ``multiple``, ``organizes`` y ``values`` (``slug``, ``name``), sin palabras clave ni ejemplos.
    taxonomy_axes: Mapped[list[AxisSummary]] = mapped_column(JSON, default=list, server_default="[]")
    #: Prompt (``prompt_id``, ``version``, ``source``, ``sha256``) y modelo de cada tarea de IA de la construcción
    #: (``Context.ai_provenance``, migración ``0018``); vacío sin IA o en contextos anteriores.
    ai_provenance: Mapped[list[ProvenanceSummary]] = mapped_column(JSON, default=list, server_default="[]")
    #: Frescura respecto a la caché del último escaneo (``check_context_freshness``, migración ``0019``): ``checked_at``,
    #: ``up_to_date``, recuentos de ``changed``/``added``/``removed``/``unknown``, ``stale_site`` y unos pocos
    #: ejemplos con rutas relativas. Nula si aún no se ha comprobado.
    freshness: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    #: Decisiones de personas de la construcción (W5, ``0020``): cuántas se aplicaron y las que no, con su motivo
    #: (``decision_id``, ``document_key``, ``reason``, ``detail``).
    decisions_applied: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    stale_decisions: Mapped[list[DecisionIssueSummary]] = mapped_column(JSON, default=list, server_default="[]")
    orphan_decisions: Mapped[list[DecisionIssueSummary]] = mapped_column(JSON, default=list, server_default="[]")
    #: Versiones de un documento (W6, F5; ``0021``): modo de la construcción, grupos (``key``, ``members`` con ruta
    #: relativa, ``versions``, ``current``, ``confirmed``) y versiones antiguas fuera del contexto con ``current_only``.
    versions_mode: Mapped[str | None] = mapped_column(String(16), default=None)
    #: Si esa construcción agrupó versiones entre formatos (``0030``); nulo en las anteriores a la 2.5.0.
    versions_across_extensions: Mapped[bool | None] = mapped_column(default=None)
    version_groups: Mapped[list[VersionGroupSummary]] = mapped_column(JSON, default=list, server_default="[]")
    superseded: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    superseded_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    built_by_run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"), default=None)
    built_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


ManifestVersionAction = Literal["save", "delete", "restore", "history_clear"]


class ProjectManifestVersion(Base):
    """Versión anterior de ``taxonomy_manifest.md`` (1.8.0): lo que había **antes** de guardar, borrar, restaurar o
    vaciar el histórico, para poder deshacerlo. ``markdown`` nulo = no había manifiesto.

    Se conservan las ``MAX_MANIFEST_VERSIONS`` últimas por proyecto (``app/domain/context/manifest_versions.py``).
    ``domains`` y ``material_types`` son los recuentos del catálogo de esa versión, nulos si no era válida. Los
    proyectos se borran de forma lógica: las versiones solo se van con el proyecto si alguna vez se purga.
    """

    __tablename__ = "project_manifest_versions"
    __table_args__ = (
        CheckConstraint("action IN ('save', 'delete', 'restore', 'history_clear')", name="action"),
        Index("ix_project_manifest_versions_project_created", "project_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    action: Mapped[str] = mapped_column(String(16))
    markdown: Mapped[str | None] = mapped_column(Text, default=None)
    domains: Mapped[int | None] = mapped_column(Integer, default=None)
    material_types: Mapped[int | None] = mapped_column(Integer, default=None)


class ContextDocument(Base):
    """Documento del contexto (Fase 7): clasificado en un dominio o, con ``domain_slug`` nulo, sin clasificar.

    Rutas relativas: ``folder`` + ``path`` del original en el origen y ``organized_path`` de la copia dentro de la
    carpeta del proyecto en el destino (nula si no se copió). ``failed`` marca los que doc_organize no pudo copiar (G27).
    """

    __tablename__ = "context_documents"
    __table_args__ = (
        Index("ix_context_documents_project_domain", "project_id", "domain_slug", "seq"),
        Index("ix_context_documents_project_language", "project_id", "language"),
        Index("ix_context_documents_project_key", "project_id", "document_key"),
    )

    project_id: Mapped[int] = mapped_column(
        ForeignKey("project_contexts.project_id", ondelete="CASCADE"), primary_key=True
    )
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    domain_slug: Mapped[str | None] = mapped_column(String(128), default=None)
    title: Mapped[str] = mapped_column(String(1024))
    document_type: Mapped[str | None] = mapped_column(String(64), default=None)
    material_type: Mapped[str | None] = mapped_column(String(128), default=None)
    material_type_name: Mapped[str | None] = mapped_column(String(256), default=None)
    folder: Mapped[str] = mapped_column(String(4096))
    path: Mapped[str] = mapped_column(String(4096))
    organized_path: Mapped[str | None] = mapped_column(String(4096), default=None)
    failed: Mapped[bool] = mapped_column(default=False)
    #: ``rules`` o ``ai`` (quién lo clasificó, Fase 8); nulo si no se clasificó.
    classified_by: Mapped[str | None] = mapped_column(String(8), default=None)
    # 1.5.0 (doc_organize 1.5.0): propiedades del documento y trazabilidad de la clasificación. Nulos (o ``[]``) en
    # contextos anteriores hasta reconstruir.
    author: Mapped[str | None] = mapped_column(String(500), default=None)
    description: Mapped[str | None] = mapped_column(Text, default=None)
    keywords: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    language: Mapped[str | None] = mapped_column(String(8), default=None)
    #: Campos que rellenó la IA (``description``, ``keywords``) porque el documento no los declaraba.
    ai_filled: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    rules_domain: Mapped[str | None] = mapped_column(String(128), default=None)
    rules_confidence: Mapped[float | None] = mapped_column(Float, default=None)
    ai_domain: Mapped[str | None] = mapped_column(String(128), default=None)
    ai_confidence: Mapped[float | None] = mapped_column(Float, default=None)
    ai_reasoning: Mapped[str | None] = mapped_column(String(500), default=None)
    material_type_confidence: Mapped[float | None] = mapped_column(Float, default=None)
    #: Lo que asignaron las reglas en el tipo de material aunque lo sustituyera la IA (``ai_scope="all"``, doc_organize
    #: 2.7.0; migración ``3002``), como ``rules_domain`` en el dominio. Nulos en contextos anteriores.
    rules_material_type: Mapped[str | None] = mapped_column(String(128), default=None)
    rules_material_type_confidence: Mapped[float | None] = mapped_column(Float, default=None)
    #: Por qué no se clasificó (1.6.0, G42): ``incomplete_artifacts`` (sin ``.md`` o ``.json``) o ``below_threshold``
    #: (las reglas no llegan al umbral y la IA no lo asignó). Nulo si está clasificado o en contextos anteriores.
    unclassified_reason: Mapped[str | None] = mapped_column(String(32), default=None)
    # W5 (doc_organize 2.0, F6; migración ``0020``): clave de las decisiones (``<carpeta>/<ruta>`` relativa a la raíz de
    # la ubicación de origen), huella del original y versión del documento. Nulos en contextos anteriores.
    document_key: Mapped[str | None] = mapped_column(String(4096), default=None)
    source_sha256: Mapped[str | None] = mapped_column(String(64), default=None)
    version: Mapped[str | None] = mapped_column(String(64), default=None)
    version_group: Mapped[str | None] = mapped_column(String(4096), default=None)
    is_current: Mapped[bool | None] = mapped_column(default=None)


class ContextDocumentAxisValue(Base):
    """Un valor de un eje de un documento del contexto (doc_organize 2.0, ``AxisValue``; migración ``0017``, U3).

    Tabla **genérica** para todos los ejes (dominio, tipo de material y los que solo etiquetan), indexada para filtrar y
    contar por ``(project_id, axis, slug)``. ``context_documents.domain_slug``/``material_type`` repiten los de los ejes
    organizadores. ``classified_by``: ``rules``, ``semantic``, ``ai`` o ``human``; ``evidence_verified`` nulo sin cita.
    """

    __tablename__ = "context_document_axis_values"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "seq"],
            ["context_documents.project_id", "context_documents.seq"],
            name="document",
            ondelete="CASCADE",
        ),
        Index("ix_context_document_axis_values_project_axis_slug", "project_id", "axis", "slug"),
    )

    project_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    axis: Mapped[str] = mapped_column(String(41), primary_key=True)
    slug: Mapped[str] = mapped_column(String(128), primary_key=True)
    name: Mapped[str] = mapped_column(String(256))
    confidence: Mapped[float | None] = mapped_column(Float, default=None)
    classified_by: Mapped[str | None] = mapped_column(String(8), default=None)
    evidence_verified: Mapped[bool | None] = mapped_column(default=None)
    #: Cita literal que dio la IA para el valor (2.0, D10; migración ``0018``); nula sin cita o en contextos anteriores.
    evidence: Mapped[str | None] = mapped_column(String(500), default=None)


class ContextReviewItem(Base):
    """Un motivo para revisar un documento (``review_queue`` de la última construcción, W5; migración ``0020``).

    ``seq`` apunta al documento del contexto (nulo en una decisión desfasada de un documento que ya no está).
    ``reason``: ``stale_decision``, ``unclassified``, ``rules_ai_disagreement``, ``unverified_evidence``,
    ``low_confidence`` o ``unconfirmed_version``; ``priority`` es la de la librería (0 = lo más urgente).
    """

    __tablename__ = "context_review_items"
    __table_args__ = (Index("ix_context_review_items_project_priority", "project_id", "priority", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("project_contexts.project_id", ondelete="CASCADE"))
    seq: Mapped[int | None] = mapped_column(Integer, default=None)
    document_key: Mapped[str] = mapped_column(String(4096))
    reason: Mapped[str] = mapped_column(String(32))
    priority: Mapped[int] = mapped_column(Integer)
    axis: Mapped[str | None] = mapped_column(String(41), default=None)
    value: Mapped[str | None] = mapped_column(String(128), default=None)
    confidence: Mapped[float | None] = mapped_column(Float, default=None)
    detail: Mapped[str | None] = mapped_column(String(1000), default=None)


ProposalStatus = Literal["pending", "accepted", "discarded"]


class ContextReviewProposal(Base):
    """Una propuesta del revisor (``ReviewAgent``, W7; migración ``0022``) para un documento de la cola de revisión.

    No se aplica sola (D14): ``pending`` hasta que una persona la acepta (se guarda como decisión, ``decision_id``) o
    la descarta. Una ejecución nueva del revisor sustituye a las pendientes del proyecto.
    """

    __tablename__ = "context_review_proposals"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'accepted', 'discarded')", name="status"),
        Index("ix_context_review_proposals_project_status", "project_id", "status", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"), default=None)
    document_key: Mapped[str] = mapped_column(String(4096))
    action: Mapped[str] = mapped_column(String(32))
    axes: Mapped[dict[str, list[str]]] = mapped_column(JSON, default=dict, server_default="{}")
    rationale: Mapped[str | None] = mapped_column(Text, default=None)
    evidence: Mapped[str | None] = mapped_column(Text, default=None)
    source_sha256: Mapped[str | None] = mapped_column(String(64), default=None)
    #: ``ReviewProposal.id`` de doc_organize (rc2): identifica la propuesta fuera de la web (trazabilidad).
    proposal_key: Mapped[str | None] = mapped_column(String(64), default=None)
    status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), default=None)
    decision_id: Mapped[str | None] = mapped_column(String(64), default=None)


class AiUsageRecord(Base):
    """Consumo de IA de una ejecución en una tarea (web 2.1, migración ``0026``): lo que muestra IA › Uso.

    Una fila por ejecución y tarea (``classify``, ``enrich``, ``embed``, ``taxonomy_design``, ``agent``). Solo recuentos
    y el modelo: nunca texto de los documentos ni prompts. Sobrevive a la ejecución y al proyecto (``SET NULL``, con
    el nombre del proyecto copiado). El proxy no da el coste por llamada: el coste es el gasto de la clave de LiteLLM.

    Attributes:
        calls: Documentos enviados al modelo (pasos, en los agentes; textos embebidos, en ``embed``).
        cached: Resueltos con la caché de resultados de IA, sin llamar al modelo.
        tokens_estimated: Los agentes estiman los tokens de las llamadas de las que el proxy no los informa.
    """

    __tablename__ = "ai_usage"
    __table_args__ = (
        UniqueConstraint("run_id", "task", name="uq_ai_usage_run_task"),
        Index("ix_ai_usage_created_at", "created_at"),
        Index("ix_ai_usage_project_created", "project_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    tenant_id: Mapped[int | None] = mapped_column(ForeignKey("tenants.id", ondelete="SET NULL"), default=None)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), default=None)
    project_name: Mapped[str | None] = mapped_column(String(128), default=None)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"), default=None)
    operation: Mapped[str] = mapped_column(String(32))
    task: Mapped[str] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(128), default=None)
    calls: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    cached: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    failed: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    tokens_estimated: Mapped[bool] = mapped_column(default=False, server_default=false())


class Conversation(Base):
    """Conversación del chat documental (fase 12, migración ``3003``): **privada** de ``owner_id`` dentro de un proyecto.

    Nadie más la ve, tampoco el owner del proyecto ni un admin (ADR-019 §1.7). El borrado de proyecto es lógico, así
    que ``project_delete`` y ``history_clear`` borran sus conversaciones de forma explícita.
    """

    __tablename__ = "conversations"
    __table_args__ = (Index("ix_conversations_project_owner_updated", "project_id", "owner_id", "updated_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16), default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


#: Operaciones de un turno: sin IA (fase 12) y con IA (fase 13, cola ``chat``).
CHAT_AI_OPERATIONS: tuple[str, ...] = ("answer", "summarize", "compare", "analyze")
#: Estados de un turno con IA que aún no son finales (siguen a su run).
CHAT_ACTIVE_TURN_STATUSES: tuple[str, ...] = ("queued", "running")
#: Condición del índice único parcial de turnos con IA activos (migración ``3004``).
ACTIVE_AI_TURN_WHERE: Final = "mode = 'ai' AND status IN ('queued', 'running')"


class ChatTurn(Base):
    """Un turno de una conversación (fase 12): la petición, el resultado guardado y la generación del índice usada.

    Sin IA el turno es síncrono (ADR-019 §1.2); ``client_turn_id`` lo hace idempotente. ``request`` lleva el texto, el
    modo de búsqueda y el ámbito; ``result``, recuentos, resumen del ámbito y avisos (sin el texto de los documentos,
    salvo las citas de ``chat_turn_sources``).

    Con IA (fase 13, migración ``3004``) el turno se encola: nace ``queued`` con ``result = {}`` y su ``run_id`` (cola
    ``chat``), pasa a ``running`` y acaba ``completed``, ``partial``, ``error``, ``cancelled`` o ``interrupted``
    (caída o reinicio del worker: nunca se presenta como final).
    """

    __tablename__ = "chat_turns"
    __table_args__ = (
        UniqueConstraint("conversation_id", "client_turn_id", name="uq_chat_turns_conversation_client"),
        UniqueConstraint("conversation_id", "seq", name="uq_chat_turns_conversation_seq"),
        CheckConstraint(
            "operation IN ('search', 'count', 'list', 'answer', 'summarize', 'compare', 'analyze')", name="operation"
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'partial', 'error', 'cancelled', 'interrupted')",
            name="status",
        ),
        Index("ix_chat_turns_run_id", "run_id"),
        # Un solo turno con IA activo por conversación, también con dos peticiones a la vez (fase 13).
        Index(
            "uq_chat_turns_active_ai",
            "conversation_id",
            unique=True,
            sqlite_where=text(ACTIVE_AI_TURN_WHERE),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    seq: Mapped[int] = mapped_column(Integer)
    client_turn_id: Mapped[str] = mapped_column(String(64))
    mode: Mapped[str] = mapped_column(String(16), default="search")
    operation: Mapped[str] = mapped_column(String(16))
    request: Mapped[dict[str, Any]] = mapped_column(JSON)
    result: Mapped[dict[str, Any]] = mapped_column(JSON)
    generation: Mapped[str | None] = mapped_column(String(64), default=None)
    status: Mapped[str] = mapped_column(String(16), default="completed")
    #: Run del turno con IA (cola ``chat``); ``NULL`` sin IA o si se purgó el run.
    run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"), default=None)
    #: Borrador de la respuesta mientras el modelo la escribe (fase 15, migración ``3006``): ``{"claims": [texto, ...]}``
    #: sin validar; se vacía al guardar el resultado o el error. Solo lo lee el dueño de la conversación.
    draft: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    #: Versión del asistente usada (fase 14, migración ``3005``); ``request["assistant"]`` guarda además su nombre y
    #: número, por si el asistente se borra (``SET NULL``). ``NULL`` sin asistente o con uno de los iniciales.
    assistant_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("assistant_versions.id", ondelete="SET NULL"), default=None
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class ChatTurnSource(Base):
    """Fuente ``S<ordinal>`` de un turno de búsqueda con su localizador (§8.1): salida, clave del contexto, pasaje,
    sección, páginas, tipo y cita literal (≤ 300 caracteres) con la huella del pasaje para revalidarla.

    En un turno con IA (fase 13) solo se guardan las fuentes citadas, con su ``source_id`` del turno (``S3``; ``A1``/
    ``B2`` al comparar versiones) y la cita validada (D3); ``kind`` admite ``aggregate``."""

    __tablename__ = "chat_turn_sources"
    __table_args__ = (UniqueConstraint("turn_id", "ordinal", name="uq_chat_turn_sources_turn_ordinal"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    turn_id: Mapped[int] = mapped_column(ForeignKey("chat_turns.id", ondelete="CASCADE"))
    ordinal: Mapped[int] = mapped_column(Integer)
    output: Mapped[str] = mapped_column(String(4096))
    source: Mapped[str | None] = mapped_column(String(4096), default=None)
    context_key: Mapped[str | None] = mapped_column(String(4096), default=None)
    title: Mapped[str] = mapped_column(String(1024))
    passage_id: Mapped[str] = mapped_column(String(64))
    section: Mapped[str] = mapped_column(String(1024))
    page_numbers: Mapped[list[int]] = mapped_column(JSON, default=list)
    kind: Mapped[str] = mapped_column(String(16))
    quote: Mapped[str] = mapped_column(String(300))
    #: Fragmento con las coincidencias entre U+0002 y U+0003 (como en ``/search``).
    snippet: Mapped[str] = mapped_column(String(600))
    content_hash: Mapped[str] = mapped_column(String(64))
    source_id: Mapped[str | None] = mapped_column(String(16), default=None)


#: Tipos, ámbitos y estados de un asistente (fase 14, ADR-019 §10).
ASSISTANT_KINDS: tuple[str, ...] = ("assistant", "template")
ASSISTANT_SCOPES: tuple[str, ...] = ("personal", "project")
ASSISTANT_STATUSES: tuple[str, ...] = ("draft", "published", "archived")


class Assistant(Base):
    """Asistente o plantilla de pregunta de un proyecto (fase 14, migración ``3005``; §11.1).

    ``personal``: solo lo ve su dueño. ``project``: lo ven los miembros y lo gestionan ``editor`` y ``owner``. Las
    versiones publicadas son inmutables (``assistant_versions``); el borrador es la versión con ``published = false``
    (como mucho una). ``lock_version`` sube con cada cambio: editar con uno antiguo da ``409``.
    """

    __tablename__ = "assistants"
    __table_args__ = (
        CheckConstraint("kind IN ('assistant', 'template')", name="kind"),
        CheckConstraint("scope IN ('personal', 'project')", name="scope"),
        CheckConstraint("status IN ('draft', 'published', 'archived')", name="status"),
        Index("ix_assistants_project_id", "project_id"),
        Index("ix_assistants_owner_id", "owner_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    scope: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="draft")
    lock_version: Mapped[int] = mapped_column(Integer, default=1)
    #: Número de la última versión publicada (``NULL`` si nunca se publicó).
    current_version: Mapped[int | None] = mapped_column(Integer, default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class AssistantVersion(Base):
    """Una versión de un asistente: el borrador (``published = false``) o una publicada, que ya no cambia."""

    __tablename__ = "assistant_versions"
    __table_args__ = (
        UniqueConstraint("assistant_id", "version", name="uq_assistant_versions_assistant_version"),
        CheckConstraint("operation IN ('search', 'answer', 'summarize', 'compare')", name="operation"),
        CheckConstraint("output_format IN ('text', 'list', 'table')", name="output_format"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assistant_id: Mapped[int] = mapped_column(ForeignKey("assistants.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    published: Mapped[bool] = mapped_column(default=False, server_default=false())
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(500), default="")
    instructions: Mapped[str] = mapped_column(Text, default="")
    #: Texto de la pregunta con ``{{variable}}`` (plantillas); vacío en un asistente que solo da instrucciones.
    template: Mapped[str] = mapped_column(Text, default="")
    variables: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    operation: Mapped[str] = mapped_column(String(16))
    default_scope: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    output_format: Mapped[str] = mapped_column(String(16), default="text")
    limits: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    examples: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Notification(Base):
    """Aviso para un usuario de que terminó un run suyo (web 3.16). Solo códigos que traduce el frontend: nunca rutas,
    textos de excepción ni contenido de documentos."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint("kind IN ('run_finished', 'schedule_failed')", name="kind"),
        Index("ix_notifications_user_unread", "user_id", "read_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), default=None)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"), default=None)
    kind: Mapped[str] = mapped_column(String(32))
    operation: Mapped[str | None] = mapped_column(String(32), default=None)
    status: Mapped[str | None] = mapped_column(String(16), default=None)
    error_code: Mapped[str | None] = mapped_column(String(64), default=None)
    #: Lanzado por la programación del proyecto (y no a mano).
    scheduled: Mapped[bool] = mapped_column(default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), default=None)


class ScanSchedule(Base):
    """Re-escaneo programado de un proyecto (web 3.16): diario o semanal a una hora, en nombre de ``owner_id``."""

    __tablename__ = "scan_schedules"
    __table_args__ = (
        CheckConstraint("frequency IN ('daily', 'weekly')", name="frequency"),
        CheckConstraint("hour BETWEEN 0 AND 23", name="hour"),
        CheckConstraint("weekday IS NULL OR weekday BETWEEN 0 AND 6", name="weekday"),
        Index("ix_scan_schedules_due", "enabled", "next_run_at"),
    )

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    #: Opciones del escaneo (carpetas y opciones de conversión); nunca ``force`` ni vista previa.
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    frequency: Mapped[str] = mapped_column(String(8))
    weekday: Mapped[int | None] = mapped_column(Integer, default=None)
    hour: Mapped[int] = mapped_column(Integer)
    enabled: Mapped[bool] = mapped_column(default=True)
    next_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), default=None)
    last_fired_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), default=None)
    last_run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"), default=None)
    #: ``enqueued``, ``skipped_busy`` o ``failed`` (con ``last_error_code``).
    last_status: Mapped[str | None] = mapped_column(String(16), default=None)
    last_error_code: Mapped[str | None] = mapped_column(String(64), default=None)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


UploadStatus = Literal["receiving", "quarantined", "accepted", "rejected_type", "rejected_virus", "expired", "error"]


class Upload(Base):
    """Fichero subido desde el navegador (web 3.17): espera en la cuarentena de ``/data/uploads`` hasta que el run
    ``upload_check`` valida su tipo, lo pasa por el antivirus y, si es correcto, lo publica en la carpeta de subidas
    de una carpeta de origen del proyecto. Nunca guarda el contenido; los rechazados se borran."""

    __tablename__ = "uploads"
    __table_args__ = (
        CheckConstraint(
            "status IN ('receiving', 'quarantined', 'accepted', 'rejected_type', 'rejected_virus', 'expired', 'error')",
            name="status",
        ),
        Index("ix_uploads_project_created", "project_id", "created_at"),
        Index("ix_uploads_user_created", "user_id", "created_at"),
        Index("ix_uploads_batch", "batch_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[str] = mapped_column(String(36))
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    #: Carpeta de origen del proyecto (relativa a su ubicación) en cuya carpeta de subidas se publica.
    folder: Mapped[str] = mapped_column(String(4096))
    #: Subcarpeta dentro de la carpeta de subidas (``a/b``; vacía = la propia carpeta de subidas), web 3.18.
    subpath: Mapped[str] = mapped_column(String(512), default="", server_default="")
    original_name: Mapped[str] = mapped_column(String(255))
    #: Nombre con el que quedó publicado (relativo a la carpeta de origen), solo si se aceptó.
    published_name: Mapped[str | None] = mapped_column(String(512), default=None)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    detected_type: Mapped[str | None] = mapped_column(String(16), default=None)
    status: Mapped[str] = mapped_column(String(16), default="quarantined")
    #: Código del rechazo (``type_mismatch``, ``macro``, ``zip_bomb``…) o nombre de la firma del antivirus.
    reason: Mapped[str | None] = mapped_column(String(128), default=None)
    scan_after: Mapped[bool] = mapped_column(default=True)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"), default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), default=None)
