"""Plantillas de taxonomía, perfil del proyecto y vista previa del prompt."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.integrations.doc_organize.context.requests import TEMPLATE_SOURCE, TemplateInvalidError


@dataclass(frozen=True)
class AxisInfo:
    """Un eje de una plantilla o manifiesto (doc_organize 2.0): clave, nombre, si organiza carpetas, si admite varios
    valores y cuántos valores tiene."""

    key: str
    name: str
    organizes: str | None
    multiple: bool
    values: int


@dataclass(frozen=True)
class TemplateInfo:
    """Resumen de una plantilla: catálogo de dominios y tipos de material ``(slug, nombre)`` y, desde doc_organize 2.0,
    sus ejes y lo que avisa ``inspect_taxonomy_front_matter``: ejes implícitos (formato de 1.x) y claves que no se
    usan."""

    title: str | None
    description: str | None
    domains: list[tuple[str, str]]
    material_types: list[tuple[str, str]]
    axes: list[AxisInfo] = field(default_factory=list)
    implicit_axes: list[str] = field(default_factory=list)
    ignored_keys: list[str] = field(default_factory=list)


# --- plantillas y manifiesto (también en la API) ---------------------------------------------------------------------


def _info(manifest: Any, text: str | None = None) -> TemplateInfo:
    report = _front_matter_report(text) if text is not None else None
    return TemplateInfo(
        title=manifest.title,
        description=manifest.description,
        domains=[(entry.slug, entry.name) for entry in manifest.folder_axis.entries],
        material_types=[(entry.slug, entry.name) for entry in manifest.subfolder_axis.entries],
        axes=[
            AxisInfo(
                key=axis.key,
                name=axis.name,
                organizes=axis.organizes,
                multiple=bool(axis.multiple),
                values=len(axis.entries),
            )
            for axis in manifest.axes
        ],
        implicit_axes=list(report.implicit_axes) if report else [],
        ignored_keys=list(report.ignored_keys) if report else [],
    )


def _front_matter_report(text: str) -> Any:
    """``inspect_taxonomy_front_matter`` de ``text``, o ``None`` si no se puede leer (``parse_template`` ya da el error)."""
    from doc_organize import DocOrganizeError, inspect_taxonomy_front_matter

    try:
        return inspect_taxonomy_front_matter(text)
    except DocOrganizeError, ValueError:
        return None


def parse_template(text: str) -> TemplateInfo:
    """Valida ``text`` (front matter YAML de taxonomía + prosa) con ``parse_taxonomy_template``.

    Raises:
        TemplateInvalidError: No es válido (mensaje de doc_organize, sin rutas: el origen se nombra «plantilla»).
    """
    from doc_organize import TaxonomyTemplateError, parse_taxonomy_template

    try:
        return _info(parse_taxonomy_template(text, source=TEMPLATE_SOURCE), text)
    except TaxonomyTemplateError as exc:
        raise TemplateInvalidError(str(exc)) from None


def migrate_markdown_v1(text: str) -> str | None:
    """``text`` en el formato 2.0 (``migrate_manifest_v1``) si es un manifiesto o plantilla de 1.x; ``None`` si ya es
    2.0 o no se puede migrar (doc_organize lo seguirá intentando leer y dará su error al validarlo)."""
    from doc_organize import DocOrganizeError, inspect_taxonomy_front_matter, migrate_manifest_v1

    try:
        if not inspect_taxonomy_front_matter(text).legacy_format:
            return None
        return str(migrate_manifest_v1(text))
    except DocOrganizeError, ValueError:
        return None


@dataclass(frozen=True)
class ProfileSections:
    """Secciones de un perfil de proyecto (``ProjectProfile`` de doc_organize 2.0, G2): lo que se envía al modelo."""

    context: str | None = None
    tie_breakers: str | None = None
    glossary: str | None = None
    examples: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class PromptPreview:
    """Lo que recibiría el modelo al clasificar (``render_prompt_preview``), sin llamar a nadie.

    Attributes:
        messages: ``(rol, texto)`` de cada mensaje.
        template_profile: Perfil del cuerpo de la plantilla o el manifiesto.
        project_profile: Perfil propio del proyecto (``profile.md``), que se añade detrás (D11).
        profile: El perfil compuesto que va en el prompt.
    """

    messages: list[tuple[str, str]]
    template_profile: ProfileSections | None
    project_profile: ProfileSections | None
    profile: ProfileSections | None


def profile_file(output_root: Path) -> Path:
    """``<raíz>/.doc_organize/profile.md``: perfil propio del proyecto (``PROJECT_PROFILE_FILE``, D11)."""
    from doc_organize import PROJECT_PROFILE_FILE

    return Path(Path(output_root) / Path(str(PROJECT_PROFILE_FILE)))


def _sections(profile: Any) -> ProfileSections | None:
    if profile is None or profile.is_empty:
        return None
    return ProfileSections(
        context=profile.context,
        tie_breakers=profile.tie_breakers,
        glossary=profile.glossary,
        examples=list(profile.examples),
    )


def parse_profile_text(text: str) -> ProfileSections | None:
    """Secciones de perfil de ``text`` (``parse_profile``); ``None`` si no tiene ninguna reconocida."""
    from doc_organize import parse_profile

    return _sections(parse_profile(text))


def prompt_preview(
    manifest_markdown: str, *, project_profile: str | None = None, project_root: Path | None = None
) -> PromptPreview:
    """Mensajes de la clasificación con ``manifest_markdown`` y el perfil del proyecto ``project_profile`` añadido
    detrás del de la plantilla (``render_prompt_preview``, sin llamar al modelo). Con ``project_root`` se usan los
    prompts propios del proyecto si los tiene.

    Raises:
        TemplateInvalidError: El Markdown no es una plantilla o manifiesto válido.
    """
    from doc_organize import (
        PromptRegistry,
        TaxonomyTemplateError,
        compose_profile_text,
        parse_profile,
        parse_taxonomy_template,
        render_prompt_preview,
    )

    try:
        manifest = parse_taxonomy_template(manifest_markdown, source=TEMPLATE_SOURCE)
    except TaxonomyTemplateError as exc:
        raise TemplateInvalidError(str(exc)) from None
    project = parse_profile(project_profile) if project_profile else None
    template = manifest.profile
    composed = compose_profile_text(template, project_profile)  # D11, doc_organize 2.0.0rc1
    prompts = PromptRegistry(str(project_root)) if project_root is not None else PromptRegistry()
    messages = render_prompt_preview(manifest, prompts=prompts, profile=composed)
    return PromptPreview(
        messages=[(str(m["role"]), str(m["content"])) for m in messages],
        template_profile=_sections(template),
        project_profile=_sections(project),
        profile=_sections(composed),
    )


def builtin_templates() -> dict[str, TemplateInfo]:
    """Plantillas incluidas en doc_organize por nombre (``list_builtin_templates`` + ``load_builtin_template``)."""
    from doc_organize import list_builtin_templates, load_builtin_template

    return {summary.name: _info(load_builtin_template(summary.name)) for summary in list_builtin_templates()}


def builtin_template_aliases() -> dict[str, str]:
    """Nombres antiguos de plantillas incluidas y el nombre que los sustituye (``DEPRECATED_BUILTIN_ALIASES``, 2.14.0:
    ``calidad`` → ``calidad-iso9001``). ``load_builtin_template`` los resuelve; ``list_builtin_templates`` no los lista."""
    from doc_organize.context.taxonomy_templates import DEPRECATED_BUILTIN_ALIASES

    return dict(DEPRECATED_BUILTIN_ALIASES)


def builtin_template_markdown(name: str) -> str | None:
    """Markdown de la plantilla incluida ``name`` (``render_taxonomy_template``: solo el front matter), o ``None``."""
    from doc_organize import TaxonomyTemplateError, load_builtin_template, render_taxonomy_template

    try:
        return str(render_taxonomy_template(load_builtin_template(name)))
    except TaxonomyTemplateError:
        return None
