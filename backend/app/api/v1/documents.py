"""``/api/v1/projects/{id}/documents``, ``/outputs`` y ``/search``: caché, visor de salidas y búsqueda (Fase 5).

Solo lectura y para cualquier miembro del proyecto. Las exportaciones son runs (``POST /projects/{id}/runs``).
"""

from __future__ import annotations

from typing import Annotated, Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Query
from fastapi.responses import Response

from app.api.deps import CurrentUser, DbSession, SettingsDep
from app.api.v1.listing import DocumentSort, LimitQuery, OffsetQuery, OrderQuery, listing
from app.api.v1.schemas import (
    DocumentOut,
    DocumentPage,
    IncompleteDocumentOut,
    IncompleteDocumentPage,
    MimeTypeList,
    MimeTypeOut,
    SearchHitOut,
    SearchPage,
    SubfolderList,
    SubfolderOut,
)
from app.api.v1.schemas.chat import OutputAnnotations, OutputPages
from app.domain.documents import service as documents
from app.domain.passages.query import VisibleFn, incomplete_documents, search_passages
from app.domain.passages.store import folder_of, in_project
from app.domain.projects import exclusions
from app.domain.projects import service as projects
from app.domain.projects.exclusions import OutputExclusion
from app.domain.projects.service import state_dir

router = APIRouter(prefix="/projects", tags=["documents"])

#: ``ConversionStatus`` de doc_organize (filtro de la lista, G22).
ConversionFilter = Literal["pending", "in_progress", "success", "error", "ocr_pending", "ocr_in_progress"]

#: Subcarpeta de la carpeta de origen (3.4.0): ella y lo que cuelga de ella, con «/». La valida doc_organize.
SubfolderQuery = Annotated[
    str | None,
    Query(max_length=4096, description="Solo esta subcarpeta de la carpeta de origen y lo que cuelga de ella (3.4.0)"),
]
PartialQuery = Annotated[
    bool | None, Query(description="Solo los convertidos a medias (o, con false, solo los demás; 3.19.0)")
]

_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"description": "No autenticado"},
    404: {"description": "Proyecto no encontrado (o sin acceso)"},
}


@router.get(
    "/{project_id}/documents",
    response_model=DocumentPage,
    summary="Documentos del proyecto",
    responses={
        **_ERRORS,
        403: {"description": "Orden por propietario sin ser owner del proyecto (owner_order_forbidden)"},
        422: {
            "description": (
                "La carpeta no es de origen del proyecto (folder_not_saved) o la subcarpeta no vale (subfolder_invalid)"
            )
        },
    },
)
def list_documents(
    project_id: int,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    search_text: Annotated[
        str | None,
        Query(
            alias="search",
            max_length=200,
            description="Texto en la ruta relativa a la carpeta (sin distinguir mayúsculas)",
        ),
    ] = None,
    folder: Annotated[str | None, Query(max_length=4096, description="Solo esta carpeta de origen")] = None,
    conversion_status: Annotated[
        ConversionFilter | None, Query(description="Solo documentos con este estado de conversión")
    ] = None,
    limit: LimitQuery = 100,
    offset: OffsetQuery = 0,
    sort: Annotated[
        DocumentSort | None,
        Query(description="Columna por la que ordenar (sin ella, carpeta y ruta); owner_name solo para owners"),
    ] = None,
    order: OrderQuery = "asc",
    mime_type: Annotated[
        list[str] | None,
        Query(
            max_length=documents.MAX_MIME_TYPES,
            description="Solo documentos de alguno de estos tipos MIME (se repite, 1.6.0)",
        ),
    ] = None,
    subfolder: SubfolderQuery = None,
    partial: PartialQuery = None,
) -> DocumentPage:
    """Documentos de la caché de doc_organize (por carpeta de origen y ruta si no se pide otro orden), con su estado
    de conversión. La búsqueda mira la ruta relativa a la carpeta, nunca la del servidor. Lo excluido del proyecto que
    siga en la caché ni aparece ni cuenta (ADR-017)."""
    access = projects.get_access(db, project_id, user)
    rows, total = documents.list_documents(
        settings,
        access.project,
        folder=folder,
        search=search_text,
        conversion_status=conversion_status,
        limit=limit,
        offset=offset,
        listing=listing(None, sort, order),
        # El propietario es un dato personal: solo para owner (y admin, que entra como owner).
        include_owner=access.role == "owner",
        mime_type=mime_type,
        subfolder=subfolder,
        exclusion=exclusions.effective(db, access.project),
        partial=partial,
    )
    return DocumentPage(items=[DocumentOut.model_validate(row) for row in rows], total=total)


@router.get(
    "/{project_id}/documents/incomplete",
    response_model=IncompleteDocumentPage,
    summary="Documentos a los que les faltan páginas",
    responses={**_ERRORS, 422: {"description": "La carpeta no es de origen del proyecto (folder_not_saved)"}},
)
def list_incomplete_documents(
    project_id: int,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    folder: Annotated[str | None, Query(max_length=4096, description="Solo esta carpeta de origen")] = None,
    limit: LimitQuery = 50,
    offset: OffsetQuery = 0,
) -> IncompleteDocumentPage:
    """Documentos convertidos con páginas sin texto o sin procesar (3.19.0), según el inventario del último índice de
    búsqueda. Es una ruta propia y no un filtro de la lista: los recuentos no están en la caché de doc_organize."""
    access = projects.get_access(db, project_id, user)
    project = access.project
    found = incomplete_documents(
        state_dir(settings, project.id),
        visible=output_visibility(
            project.source_subpaths,
            documents.select_folders(project, folder),
            OutputExclusion(project.source_subpaths, exclusions.effective(db, project)),
        ),
        limit=limit,
        offset=offset,
    )
    return IncompleteDocumentPage(
        items=[
            IncompleteDocumentOut(
                output_path=d.output,
                title=d.title,
                folder=d.folder,
                path=d.source,
                pages_total=d.pages_total,
                pages_without_text=d.pages_without_text,
                pages_unknown=d.pages_unknown,
            )
            for d in found.documents
        ],
        total=found.total,
        indexed_at=found.built_at,
        index_status=found.status,
    )


@router.get(
    "/{project_id}/documents/mime-types",
    response_model=MimeTypeList,
    summary="Tipos MIME de los documentos",
    responses={**_ERRORS, 422: {"description": "La carpeta no es de origen del proyecto (folder_not_saved)"}},
)
def list_mime_types(
    project_id: int,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    search_text: Annotated[
        str | None, Query(alias="search", max_length=200, description="Mismo filtro que la lista de documentos")
    ] = None,
    folder: Annotated[str | None, Query(max_length=4096, description="Solo esta carpeta de origen")] = None,
    conversion_status: Annotated[ConversionFilter | None, Query(description="Solo este estado de conversión")] = None,
    subfolder: SubfolderQuery = None,
    partial: PartialQuery = None,
) -> MimeTypeList:
    """Tipos MIME de los documentos con cuántos hay de cada uno, para el filtro por tipo (doc_organize 1.6.0, G43).
    Admite los mismos filtros que la lista, salvo el propio tipo; los documentos sin tipo no cuentan."""
    access = projects.get_access(db, project_id, user)
    found = documents.mime_types(
        settings,
        access.project,
        folder=folder,
        search=search_text,
        conversion_status=conversion_status,
        subfolder=subfolder,
        exclusion=exclusions.effective(db, access.project),
        partial=partial,
    )
    return MimeTypeList(items=[MimeTypeOut(mime_type=mime, count=count) for mime, count in found])


@router.get(
    "/{project_id}/documents/subfolders",
    response_model=SubfolderList,
    summary="Subcarpetas de los documentos",
    responses={
        **_ERRORS,
        422: {
            "description": (
                "La carpeta no es de origen del proyecto (folder_not_saved), o la subcarpeta no vale o hay varias "
                "carpetas de origen sin elegir una (subfolder_invalid)"
            )
        },
    },
)
def list_subfolders(
    project_id: int,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    folder: Annotated[
        str | None, Query(max_length=4096, description="Carpeta de origen (obligatoria si el proyecto tiene varias)")
    ] = None,
    parent: Annotated[
        str, Query(max_length=4096, description="Subcarpeta cuyas hijas se listan, con «/»; vacía es la raíz")
    ] = "",
    search_text: Annotated[
        str | None, Query(alias="search", max_length=200, description="Mismo filtro que la lista de documentos")
    ] = None,
    conversion_status: Annotated[ConversionFilter | None, Query(description="Solo este estado de conversión")] = None,
    mime_type: Annotated[
        list[str] | None,
        Query(max_length=documents.MAX_MIME_TYPES, description="Solo documentos de alguno de estos tipos MIME"),
    ] = None,
    partial: PartialQuery = None,
) -> SubfolderList:
    """Subcarpetas inmediatas de ``parent`` con cuántos documentos cuelgan de cada una, con los filtros de la lista
    (3.4.0, doc_organize 2.9.0). Para navegar la lista de documentos por carpetas sin leer la caché entera."""
    access = projects.get_access(db, project_id, user)
    found = documents.subfolders(
        settings,
        access.project,
        folder=folder,
        parent=parent,
        search=search_text,
        conversion_status=conversion_status,
        mime_type=mime_type,
        exclusion=exclusions.effective(db, access.project),
        partial=partial,
    )
    return SubfolderList(items=[SubfolderOut(name=name, path=path, count=count) for name, path, count in found])


@router.get(
    "/{project_id}/outputs",
    response_class=Response,
    summary="Ver una salida convertida",
    responses={
        **_ERRORS,
        400: {"description": "Ruta no válida"},
        413: {"description": "Demasiado grande para el visor (output_too_large)"},
        415: {"description": "Tipo no permitido en el visor (output_type_not_allowed)"},
        503: {"description": "Ubicación no disponible"},
    },
)
def get_output(
    project_id: int,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    path: Annotated[str, Query(max_length=4096, description="Fichero relativo a Conversión/ del proyecto")],
) -> Any:
    """Markdown, JSON o imagen de ``Conversión/`` con tipo fijo; el navegador nunca lo interpreta como página."""
    access = projects.get_access(db, project_id, user)
    output = documents.read_output(settings, access.project, path)
    return Response(
        content=output.content,
        media_type=output.content_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
            "Content-Security-Policy": "default-src 'none'; sandbox; frame-ancestors 'none'",
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(output.name)}",
        },
    )


_VIEWER_HEADERS: dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "private, no-store",
    "Content-Security-Policy": "default-src 'none'; sandbox; frame-ancestors 'none'",
}


@router.get(
    "/{project_id}/outputs/image",
    response_class=Response,
    summary="Imagen de una salida convertida",
    responses={
        **_ERRORS,
        400: {"description": "Ruta no válida"},
        415: {"description": "No es una imagen (output_type_not_allowed)"},
        503: {"description": "Ubicación no disponible"},
    },
)
def get_output_image(
    project_id: int,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    md: Annotated[str, Query(max_length=4096, description="Markdown relativo a Conversión/ que referencia la imagen")],
    ref: Annotated[str, Query(max_length=4096, description=r"Referencia tal como aparece en el Markdown (\ o /)")],
) -> Any:
    """Imagen referenciada desde un Markdown convertido (3.9.0, G59): la referencia se normaliza y se valida aquí."""
    access = projects.get_access(db, project_id, user)
    output = documents.image_for_markdown(settings, access.project, md, ref)
    return Response(
        content=output.content,
        media_type=output.content_type,
        headers={**_VIEWER_HEADERS, "Content-Disposition": f"inline; filename*=UTF-8''{quote(output.name)}"},
    )


@router.get(
    "/{project_id}/outputs/annotations",
    response_model=OutputAnnotations,
    summary="Anotaciones de una salida para el visor",
    responses={**_ERRORS, 400: {"description": "Ruta no válida"}, 503: {"description": "Ubicación no disponible"}},
)
def get_output_annotations(
    project_id: int,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    path: Annotated[str, Query(max_length=4096, description="Markdown relativo a Conversión/")],
) -> OutputAnnotations:
    """Descripciones automáticas de imagen (para marcarlas en el visor: no son contenido del documento), secciones y
    páginas que faltan (3.19.0), leídas del JSON de conversión (3.9.0). Vacías si el Markdown no tiene JSON."""
    access = projects.get_access(db, project_id, user)
    found = documents.output_annotations(settings, access.project, path)
    pages = (
        OutputPages(total=found.pages[0], without_text=found.pages[1], unknown=found.pages[2]) if found.pages else None
    )
    return OutputAnnotations(image_descriptions=found.image_descriptions, sections=found.sections, pages=pages)


@router.get(
    "/{project_id}/search",
    response_model=SearchPage,
    summary="Buscar en el contenido",
    responses={
        **_ERRORS,
        422: {"description": "Texto vacío o demasiado largo, demasiado amplio (search_too_broad) o carpeta ajena"},
    },
)
def search_content(
    project_id: int,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    q: Annotated[str, Query(min_length=1, max_length=200, description="Palabras a buscar")],
    folder: Annotated[str | None, Query(max_length=4096, description="Solo esta carpeta de origen")] = None,
    limit: LimitQuery = 50,
    offset: OffsetQuery = 0,
) -> SearchPage:
    """Documentos convertidos con pasajes que coinciden, los más relevantes primero (índice de pasajes, 3.9.0: basta
    con alguna de las palabras; los códigos y las frases entre comillas son obligatorios). Lo que cae en una carpeta
    excluida del proyecto no aparece ni cuenta (ADR-017, 3.8.0)."""
    access = projects.get_access(db, project_id, user)
    result = search_passages(
        state_dir(settings, access.project.id),
        q,
        visible=output_visibility(
            access.project.source_subpaths,
            documents.select_folders(access.project, folder),
            OutputExclusion(access.project.source_subpaths, exclusions.effective(db, access.project)),
        ),
        limit=limit,
        offset=offset,
    )
    return SearchPage(
        items=[
            SearchHitOut(output_path=h.output, title=h.title, snippet=h.snippet, truncated=h.truncated)
            for h in result.hits
        ],
        total=result.total,
        indexed_at=result.built_at,
        index_status=result.status,
        truncated_total=result.summary.truncated if result.summary else 0,
    )


def output_visibility(project_folders: list[str], selected: list[str], excluded: OutputExclusion) -> VisibleFn:
    """Salida visible: de una de las carpetas ``selected`` del proyecto y no excluida (ADR-017)."""
    chosen = set(selected)
    every = chosen == set(project_folders)

    def visible(output: str, source: str | None, _key: str | None) -> bool:
        if not in_project(output, project_folders):
            return False
        if not every and folder_of(output, project_folders) not in chosen:
            return False
        return excluded.empty or not excluded(output, source)

    return visible
