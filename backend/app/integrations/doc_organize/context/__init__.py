"""Contexto, sitio y plantillas de taxonomía de doc_organize (WB-7.1, WB-7.2, WB-7.3; L-8, L-8a…L-8f; 2.0 en W2).

Construir y borrar el contexto solo se llama desde el subproceso de un job: importa doc_organize **dentro** de la
función (G15). Las plantillas y el manifiesto (texto pequeño, sin Docling) también los usa la API.

Firmas verificadas en el tag ``v2.0.0rc2``::

    ContextBuilder().build(project, documents: list[ConversionResult], *, candidate_domains=None, threshold=0.5,
        taxonomy_manifest=None, taxonomy_template_name=None, output_folder_name="organizado", llm=None,
        ai_scope="off", enrich=False, prompts=None, ai_cache=True, profile=None, decisions=True, scan_roots=None,
        versions="all", semantic=False, ..., on_progress=None, cancel_token=None, ai_max_failures=None,
        ai_max_documents=None, persist=True) -> Context
    Context.ai_stats (AiStats), Context.model_for_task(task), Context.taxonomy_axes, DomainDocument.classification
    TaxonomyManifest.axes / .folder_axis / .subfolder_axis / .tag_axes  # sin .domains ni .material_types (2.0)
    DomainDocument.organized_path    # .md copiado, relativo a la carpeta reorganizada (L-8d)
    Reorganizer().reorganize(project, context, on_document_copied=None, *, on_document_failed=None) -> Path
    Reorganizer().delete_output(project, context)
    SiteGenerator().generate(project, context, *, build=True, site_dir=None, timeout=None) -> SiteResult
    SiteGenerator().build_site(project, *, timeout=None)        # SiteBuildError
    SiteGenerator().delete_site(project, *, site_dir=None)
    ContextRegistry().load_context/save_context/delete_context(project)   # ContextError si output_folder_name no vale
    parse_taxonomy_template(text, *, source=) / render_taxonomy_template(manifest, body="")
    list_builtin_templates() / load_builtin_template(name)       # TaxonomyTemplateError
    load_taxonomy_manifest(project) / save_taxonomy_manifest(project, raw_markdown)

Desde 0.12.1/0.13.0 doc_organize no sigue enlaces simbólicos al copiar (G27): las raíces que recibe salen del
resolvedor de ubicaciones, ya resueltas. Desde 0.14.0 tampoco se sobrescriben documentos con el mismo nombre (G30),
las escrituras atómicas no siguen enlaces (G31) y ``Context`` valida ``output_folder_name`` al leer ``context.json``
(G32): la web ya no necesita sus rodeos.

Con doc_organize 1.5.0, ``ContextBuilder.build`` lee el ``context.json`` anterior y añade una línea a
``historial_contexto/CONTEXT_HISTORY.jsonl`` en ``output_root``, abre cada original para sus propiedades (autor,
descripción, palabras clave) y clasifica sin distinguir tildes. ``ContextRegistry.load_context`` lanza ``ContextError``
ante cualquier ``context.json`` dañado. Con 2.0 lee también los ``context.json`` y manifiestos de 1.x (los migra en
memoria) y escribe los de 2.0.
"""

from __future__ import annotations

from app.integrations.doc_organize.context.build import build_context as build_context
from app.integrations.doc_organize.context.build import delete_context as delete_context
from app.integrations.doc_organize.context.build import save_manifest as save_manifest
from app.integrations.doc_organize.context.decisions import add_decision as add_decision
from app.integrations.doc_organize.context.decisions import decisions_file as decisions_file
from app.integrations.doc_organize.context.decisions import load_decisions as load_decisions
from app.integrations.doc_organize.context.decisions import revoke_decision as revoke_decision
from app.integrations.doc_organize.context.freshness import Freshness as Freshness
from app.integrations.doc_organize.context.freshness import context_freshness as context_freshness
from app.integrations.doc_organize.context.freshness import converted_documents as converted_documents
from app.integrations.doc_organize.context.paths import ContextBuild as ContextBuild
from app.integrations.doc_organize.context.paths import ContextChangeRow as ContextChangeRow
from app.integrations.doc_organize.context.paths import check_folder_name as check_folder_name
from app.integrations.doc_organize.context.paths import context_paths as context_paths
from app.integrations.doc_organize.context.paths import existing_folder_name as existing_folder_name
from app.integrations.doc_organize.context.paths import history_file as history_file
from app.integrations.doc_organize.context.paths import manifest_file as manifest_file
from app.integrations.doc_organize.context.paths import parse_history as parse_history
from app.integrations.doc_organize.context.paths import site_dir as site_dir
from app.integrations.doc_organize.context.requests import CANCEL_POLL_SECONDS as CANCEL_POLL_SECONDS
from app.integrations.doc_organize.context.requests import MAX_ERROR_CHARS as MAX_ERROR_CHARS
from app.integrations.doc_organize.context.requests import TEMPLATE_SOURCE as TEMPLATE_SOURCE
from app.integrations.doc_organize.context.requests import AxisValueDoc as AxisValueDoc
from app.integrations.doc_organize.context.requests import ContextDoc as ContextDoc
from app.integrations.doc_organize.context.requests import ContextFolderInvalidError as ContextFolderInvalidError
from app.integrations.doc_organize.context.requests import ContextOutcome as ContextOutcome
from app.integrations.doc_organize.context.requests import ContextRequest as ContextRequest
from app.integrations.doc_organize.context.requests import DecisionInvalidError as DecisionInvalidError
from app.integrations.doc_organize.context.requests import DecisionsUnreadableError as DecisionsUnreadableError
from app.integrations.doc_organize.context.requests import KeywordMatch as KeywordMatch
from app.integrations.doc_organize.context.requests import SourceFolder as SourceFolder
from app.integrations.doc_organize.context.requests import TemplateInvalidError as TemplateInvalidError
from app.integrations.doc_organize.context.requests import location_root as location_root
from app.integrations.doc_organize.context.requests import scan_roots as scan_roots
from app.integrations.doc_organize.context.templates import AxisInfo as AxisInfo
from app.integrations.doc_organize.context.templates import ProfileSections as ProfileSections
from app.integrations.doc_organize.context.templates import PromptPreview as PromptPreview
from app.integrations.doc_organize.context.templates import TemplateInfo as TemplateInfo
from app.integrations.doc_organize.context.templates import builtin_template_aliases as builtin_template_aliases
from app.integrations.doc_organize.context.templates import builtin_template_markdown as builtin_template_markdown
from app.integrations.doc_organize.context.templates import builtin_templates as builtin_templates
from app.integrations.doc_organize.context.templates import migrate_markdown_v1 as migrate_markdown_v1
from app.integrations.doc_organize.context.templates import parse_profile_text as parse_profile_text
from app.integrations.doc_organize.context.templates import parse_template as parse_template
from app.integrations.doc_organize.context.templates import profile_file as profile_file
from app.integrations.doc_organize.context.templates import prompt_preview as prompt_preview
