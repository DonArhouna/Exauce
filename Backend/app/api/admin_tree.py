"""Administration de l'arbre des services — contrat `/admin/content/tree`.

Règles verrouillées ici :

- `source_key` est **immuable** : généré à la création (`admin-<type>-<hex>`),
  jamais accepté en entrée, jamais réécrit ;
- le slug d'une famille ou d'un domaine ne change qu'avec un rôle `admin` ou
  `super_admin`, et l'ancienne ancre laisse une redirection 301 ;
- la suppression est **logique** (`status = 'archived'`) : refusée si le nœud
  a des enfants (sauf cascade confirmée par un administrateur) ou s'il est le
  dernier nœud publié de son niveau ; une famille ou un domaine publié laisse
  une redirection 301 vers son parent, et le nœud reste restaurable
  (`PATCH {is_active: true}`) avec ses versions ;
- la restauration a sa propre route (`POST /admin/tree/{id}/restore`) : elle
  remet le statut d'avant archivage (`archived_from_status`), retire la 301
  créée par la suppression et rend l'ancienne URL publique répondante ;
  `PATCH {is_active}` ne fait qu'activer ou désactiver un nœud vivant ;
- le public ne lit que `status = 'published'` (une désactivation retire le
  nœud et sa descendance de l'arbre public) ;
- chaque écriture de traduction archive la version précédente dans
  `content_versions` ; la restauration réécrit le brouillon et archive l'état
  courant.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require
from app.core.db import get_session
from app.core.errors import ApiError
from app.models.auth import User
from app.models.content import ContentNode
from app.models.i18n import ContentVersion, EntityTranslation, Redirect
from app.services.editorial import (
    LANGS,
    audit,
    check_lang,
    check_langs,
    load_translations,
    publish_translations,
    unique_slug,
    write_translation,
)

router = APIRouter(prefix="/admin", tags=["admin-content"])

MODULE = "tree"

#: Types de nœuds ayant une URL publique (`/fr/services/...`).
PUBLIC_TYPES = frozenset({"family", "domain"})

#: Type de parent autorisé pour chaque niveau.
PARENT_TYPE: dict[str, str | None] = {
    "family": None,
    "domain": "family",
    "group": "domain",
    "service": "group",
}

#: Clé de descendance dans la réponse (forme du contrat ServicesTree).
CHILD_KEY: dict[str, str] = {"family": "domains", "domain": "groups", "group": "services"}

ADMIN_ROLES = frozenset({"admin", "super_admin"})


class NodeTranslationInput(BaseModel):
    """Titre et ancre d'une langue ; `slug` vide = dérivé du titre."""

    title: str = Field(min_length=1, max_length=160)
    slug: str | None = Field(default=None, max_length=150)
    tagline: str | None = Field(default=None, max_length=240)
    intro: str | None = Field(default=None, max_length=4000)

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("champ requis")
        return value


class NodeUpsert(BaseModel):
    """Corps de `POST /admin/content/tree` (schéma `NodeUpsert`)."""

    node_type: str
    parent_id: uuid.UUID | None = None
    position: int | None = Field(default=None, ge=0)
    is_active: bool = True
    translations: dict[str, NodeTranslationInput] = Field(default_factory=dict)

    @field_validator("node_type")
    @classmethod
    def _node_type(cls, value: str) -> str:
        if value not in PARENT_TYPE:
            raise ValueError("node_type attendu : family, domain, group ou service")
        return value


class NodePatch(BaseModel):
    """Corps de `PATCH /admin/tree/{id}` : activation et rang."""

    is_active: bool | None = None
    position: int | None = Field(default=None, ge=0)


class NodeMove(BaseModel):
    """Corps de `POST /admin/tree/{id}/move`."""

    new_parent_id: uuid.UUID | None = None
    position: int | None = Field(default=None, ge=0)


class NodeTranslationWrite(BaseModel):
    """Corps de `PUT /admin/content/node/{id}/translation/{lang}`."""

    data: NodeTranslationInput
    expected_version: int | None = None


# ------------------------------------------------------------------ lecture --


def _serialize(
    node: ContentNode,
    translations: dict[str, EntityTranslation],
) -> dict[str, Any]:
    """Nœud d'administration : statut, activation et traductions comprises."""
    langs: dict[str, Any] = {}
    for lang in LANGS:
        row = translations.get(lang)
        data = dict(row.data) if row is not None else {}
        langs[lang] = {
            "title": str(data.get("title") or ""),
            "slug": row.slug if row is not None else None,
            "tagline": data.get("tagline") or None,
            "intro": data.get("intro") or None,
            "status": row.status if row is not None else "missing",
            "has_published": row is not None and row.published_data is not None,
        }
    chosen = translations.get(LANGS[0])
    payload: dict[str, Any] = {
        "id": node.id,
        "source_key": node.source_key,
        "node_type": node.node_type,
        "parent_id": node.parent_id,
        "position": node.position,
        "status": node.status,
        "is_active": node.status == "published",
        "slug": chosen.slug if chosen is not None else "",
        "title": str((chosen.data if chosen is not None else {}).get("title") or ""),
        "tagline": (chosen.data.get("tagline") if chosen is not None else None) or None,
        "intro": (chosen.data.get("intro") if chosen is not None else None) or None,
        "is_fallback": False,
        "translations": langs,
    }
    child_key = CHILD_KEY.get(node.node_type)
    if child_key:
        payload[child_key] = []
    return payload


def _check_node_type(node_type: str) -> None:
    """Le contrat est générique (`{type}`) ; seul `node` est servi ici."""
    if node_type != "node":
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            f"Type de contenu non géré par l'arbre : {node_type}.",
            errors=[{"field": "type", "code": "UNSUPPORTED", "message": "Attendu : node."}],
        )


async def _load_node(db: AsyncSession, node_id: uuid.UUID) -> ContentNode:
    node = (
        await db.execute(select(ContentNode).where(ContentNode.id == node_id))
    ).scalar_one_or_none()
    if node is None:
        raise ApiError(404, "CONTENT_NOT_FOUND", "Nœud introuvable.")
    return node


async def _detail(db: AsyncSession, node: ContentNode) -> dict[str, Any]:
    translations = await load_translations(db, entity_type="node", entity_ids=[node.id])
    return _serialize(node, translations.get(node.id, {}))


async def _all_nodes(db: AsyncSession, *, include_archived: bool = False) -> list[ContentNode]:
    """Nœuds vivants ; `include_archived` rend aussi les suppressions logiques."""
    statement = select(ContentNode).order_by(ContentNode.position, ContentNode.source_key)
    if not include_archived:
        statement = statement.where(ContentNode.status != "archived")
    return list((await db.execute(statement)).scalars())


@router.get("/content/tree")
async def admin_get_tree(
    ctx: Annotated[AuthContext, Depends(require(MODULE, "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
    include_archived: bool = Query(default=False),
) -> dict[str, Any]:
    """Arbre complet — tous statuts, brouillons compris, archivés sur demande."""
    nodes = await _all_nodes(db, include_archived=include_archived)
    translations = await load_translations(
        db, entity_type="node", entity_ids=[node.id for node in nodes]
    )
    items = {node.id: _serialize(node, translations.get(node.id, {})) for node in nodes}
    roots: list[dict[str, Any]] = []
    for node in nodes:
        current = items[node.id]
        parent = items.get(node.parent_id) if node.parent_id is not None else None
        if parent is None:
            roots.append(current)
            continue
        child_key = CHILD_KEY.get(parent["node_type"])
        if child_key:
            parent[child_key].append(current)
    families = [item for item in roots if item["node_type"] == "family"]
    return {
        "lang": LANGS[0],
        "default_lang": LANGS[0],
        "alternate": {"fr": "/fr/services", "en": "/en/services"},
        "fallback": None,
        "families": families,
        "orphans": [item for item in roots if item["node_type"] != "family"],
    }


# ------------------------------------------------------------------ mutations --


async def _check_parent(db: AsyncSession, node_type: str, parent_id: uuid.UUID | None) -> None:
    expected = PARENT_TYPE[node_type]
    if expected is None:
        if parent_id is not None:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "Une famille n'a pas de parent.",
                errors=[
                    {"field": "parent_id", "code": "INVALID_PARENT", "message": "Parent interdit."}
                ],
            )
        return
    if parent_id is None:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            f"Un nœud {node_type} exige un parent {expected}.",
            errors=[{"field": "parent_id", "code": "REQUIRED", "message": "Parent requis."}],
        )
    parent = await _load_node(db, parent_id)
    if parent.node_type != expected:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            f"Le parent d'un nœud {node_type} doit être un {expected}.",
            errors=[
                {
                    "field": "parent_id",
                    "code": "INVALID_PARENT",
                    "message": "Type de parent invalide.",
                }
            ],
        )


async def _next_position(db: AsyncSession, parent_id: uuid.UUID | None) -> int:
    statement = select(func.max(ContentNode.position))
    if parent_id is None:
        statement = statement.where(ContentNode.parent_id.is_(None))
    else:
        statement = statement.where(ContentNode.parent_id == parent_id)
    current = (await db.execute(statement)).scalar_one()
    return int(current or 0) + 1


async def _is_descendant(db: AsyncSession, candidate: uuid.UUID, ancestor: uuid.UUID) -> bool:
    """Vrai si `candidate` est `ancestor` ou l'un de ses descendants."""
    current: uuid.UUID | None = candidate
    seen: set[uuid.UUID] = set()
    while current is not None and current not in seen:
        if current == ancestor:
            return True
        seen.add(current)
        row = (
            await db.execute(select(ContentNode.parent_id).where(ContentNode.id == current))
        ).first()
        current = row[0] if row is not None else None
    return False


async def _subtree(
    db: AsyncSession, root_id: uuid.UUID, *, include_archived: bool = False
) -> list[ContentNode]:
    """Le nœud et tous ses descendants (ordre indifférent)."""
    nodes = await _all_nodes(db, include_archived=include_archived)
    by_id = {node.id: node for node in nodes}
    children: dict[uuid.UUID | None, list[uuid.UUID]] = {}
    for node in nodes:
        children.setdefault(node.parent_id, []).append(node.id)
    result: list[ContentNode] = []
    seen: set[uuid.UUID] = set()
    stack: list[uuid.UUID] = [root_id]
    while stack:
        current = stack.pop()
        found = by_id.get(current)
        if found is None or current in seen:
            continue
        seen.add(current)
        result.append(found)
        stack.extend(children.get(current, []))
    return result


async def _tree_state(
    db: AsyncSession, lang: str
) -> tuple[dict[uuid.UUID, ContentNode], dict[uuid.UUID, str]]:
    """Nœuds vivants et ancre de chacun dans une langue."""
    nodes = {node.id: node for node in await _all_nodes(db)}
    rows = (
        await db.execute(
            select(EntityTranslation.entity_id, EntityTranslation.slug).where(
                EntityTranslation.entity_type == "node",
                EntityTranslation.lang == lang,
                EntityTranslation.slug.is_not(None),
            )
        )
    ).all()
    return nodes, {entity_id: slug for entity_id, slug in rows if slug}


def _path(
    nodes: dict[uuid.UUID, ContentNode],
    slugs: dict[uuid.UUID, str],
    node_id: uuid.UUID,
    lang: str,
) -> str | None:
    """`/<lang>/services/<famille>[/<domaine>]` ; `None` hors URL publique.

    Une famille sans domaine a déjà une URL ; un domaine porte le slug de sa
    famille dans la même langue. Les groupes et prestations n'ont pas d'URL.
    """
    chain: list[uuid.UUID] = []
    current: uuid.UUID | None = node_id
    while current is not None:
        node = nodes.get(current)
        if node is None or current in chain:
            return None
        chain.insert(0, current)
        current = node.parent_id
    if not chain or nodes[chain[0]].node_type != "family" or len(chain) > 2:
        return None
    parts: list[str] = []
    for item in chain:
        slug = slugs.get(item)
        if not slug:
            return None
        parts.append(slug)
    return f"/{lang}/services/{'/'.join(parts)}"


async def _snapshot_paths(
    db: AsyncSession, node_ids: list[uuid.UUID], langs: tuple[str, ...] = LANGS
) -> dict[str, dict[uuid.UUID, str | None]]:
    """Chemins publics avant mutation, par langue (`None` hors URL publique)."""
    snapshot: dict[str, dict[uuid.UUID, str | None]] = {}
    for lang in langs:
        nodes, slugs = await _tree_state(db, lang)
        snapshot[lang] = {node_id: _path(nodes, slugs, node_id, lang) for node_id in node_ids}
    return snapshot


async def _write_redirects(
    db: AsyncSession,
    *,
    affected: list[uuid.UUID],
    before: dict[str, dict[uuid.UUID, str | None]],
) -> None:
    """301 de chaque ancien chemin vers le nouveau (renommage, déplacement).

    Une famille renommée redirige aussi ses domaines ; un domaine déplacé
    redirige son ancienne URL vers celle de son nouveau parent. Une
    redirection existante pour le même ancien chemin est réécrite.
    """
    for lang, previous in before.items():
        nodes, slugs = await _tree_state(db, lang)
        for node_id in affected:
            old_path = previous.get(node_id)
            new_path = _path(nodes, slugs, node_id, lang)
            if not old_path or not new_path or old_path == new_path:
                continue
            existing = (
                await db.execute(select(Redirect).where(Redirect.old_path == old_path))
            ).scalar_one_or_none()
            if existing is None:
                db.add(
                    Redirect(
                        entity_type="node",
                        entity_id=node_id,
                        lang=lang,
                        old_path=old_path,
                        target_path=new_path,
                        status_code=301,
                        auto_generated=True,
                    )
                )
                continue
            existing.entity_type = "node"
            existing.entity_id = node_id
            existing.lang = lang
            existing.target_path = new_path
            existing.status_code = 301
            existing.auto_generated = True


@router.post("/content/tree", status_code=201)
async def admin_create_node(
    payload: NodeUpsert,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require(MODULE, "create"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Crée un nœud en brouillon ; `source_key` généré et figé."""
    check_langs(ctx, MODULE, "create", list(payload.translations))
    await _check_parent(db, payload.node_type, payload.parent_id)
    position = payload.position
    if position is None:
        position = await _next_position(db, payload.parent_id)

    node = ContentNode(
        parent_id=payload.parent_id,
        node_type=payload.node_type,
        position=position,
        source_key=f"admin-{payload.node_type}-{uuid.uuid4().hex[:8]}",
        status="draft",
    )
    db.add(node)
    await db.flush()
    for lang, translation in payload.translations.items():
        await write_translation(
            db,
            entity_type="node",
            entity_id=node.id,
            lang=lang,
            data=translation.model_dump(exclude_none=True),
            slug=await unique_slug(
                db, entity_type="node", lang=lang, base=translation.slug or translation.title
            ),
            published=False,
        )
    await audit(
        db,
        request=request,
        ctx=ctx,
        action="tree.create",
        entity_type="node",
        entity_id=node.id,
        after={"node_type": node.node_type, "source_key": node.source_key},
    )
    await db.commit()
    return await _detail(db, node)


@router.patch("/tree/{node_id}")
async def admin_patch_node(
    node_id: uuid.UUID,
    payload: NodePatch,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require(MODULE, "move"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Active/désactive (publication immédiate) et fixe le rang."""
    node = await _load_node(db, node_id)
    before = {"status": node.status, "position": node.position}
    if payload.is_active is not None:
        if payload.is_active:
            await publish_translations(db, entity_type="node", entity_id=node.id)
        node.status = "published" if payload.is_active else "draft"
    if payload.position is not None:
        node.position = payload.position
    await audit(
        db,
        request=request,
        ctx=ctx,
        action="tree.update",
        entity_type="node",
        entity_id=node.id,
        before=before,
        after={"status": node.status, "position": node.position},
    )
    await db.commit()
    return await _detail(db, node)


@router.post("/tree/{node_id}/move")
async def admin_move_node(
    node_id: uuid.UUID,
    payload: NodeMove,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require(MODULE, "move"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Déplace un nœud sous un parent du type attendu, sans cycle."""
    node = await _load_node(db, node_id)
    if payload.new_parent_id is not None and await _is_descendant(
        db, payload.new_parent_id, node.id
    ):
        raise ApiError(
            400,
            "VALIDATION_ERROR",
            "Un nœud ne peut pas être déplacé sous lui-même.",
            errors=[{"field": "new_parent_id", "code": "CYCLE", "message": "Cycle interdit."}],
        )
    await _check_parent(db, node.node_type, payload.new_parent_id)
    subtree = [item.id for item in await _subtree(db, node.id)]
    before_paths = await _snapshot_paths(db, subtree)
    before = {
        "parent_id": str(node.parent_id) if node.parent_id else None,
        "position": node.position,
    }
    node.parent_id = payload.new_parent_id
    if payload.position is not None:
        node.position = payload.position
    await db.flush()
    await _write_redirects(db, affected=subtree, before=before_paths)
    await audit(
        db,
        request=request,
        ctx=ctx,
        action="tree.move",
        entity_type="node",
        entity_id=node.id,
        before=before,
        after={
            "parent_id": str(node.parent_id) if node.parent_id else None,
            "position": node.position,
        },
    )
    await db.commit()
    return await _detail(db, node)


@router.delete("/tree/{node_id}", status_code=204)
async def admin_delete_node(
    node_id: uuid.UUID,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require(MODULE, "delete"))],
    db: Annotated[AsyncSession, Depends(get_session)],
    cascade: bool = Query(default=False),
) -> None:
    """Suppression **logique** : `status = 'archived'`.

    Refusée si le nœud a des enfants (sauf `cascade=true`, réservé aux
    administrateurs) ou s'il est le dernier nœud **publié** de son niveau.
    Un brouillon se supprime librement. Une famille ou un domaine publié
    laisse une 301 vers son parent ; la ligne et ses versions restent en base,
    donc `PATCH {is_active: true}` restaure le nœud.
    """
    node = await _load_node(db, node_id)
    if node.status == "archived":
        raise ApiError(404, "CONTENT_NOT_FOUND", "Nœud introuvable.")
    admin = bool(ADMIN_ROLES.intersection(ctx.role_codes))
    subtree = await _subtree(db, node.id)
    children = [item for item in subtree if item.id != node.id]
    if children and not cascade:
        raise ApiError(
            409,
            "CONFLICT",
            "Ce nœud a des enfants : déplacez-les ou confirmez la suppression en cascade.",
        )
    if children and not admin:
        raise ApiError(
            403,
            "FORBIDDEN",
            "La suppression en cascade est réservée à un administrateur.",
        )

    was_published = node.status == "published"
    if was_published:
        others = (
            await db.execute(
                select(func.count())
                .select_from(ContentNode)
                .where(
                    ContentNode.node_type == node.node_type,
                    ContentNode.status == "published",
                    ContentNode.id != node.id,
                )
            )
        ).scalar_one()
        if int(others) == 0:
            raise ApiError(
                409,
                "LAST_NODE",
                f"Suppression refusée : c'est le dernier nœud publié de niveau {node.node_type}.",
            )
        if node.node_type in PUBLIC_TYPES and not admin:
            raise ApiError(
                403,
                "FORBIDDEN",
                "Seul un administrateur peut retirer une famille ou un domaine publié.",
            )

    # Chemins publics avant archivage : ils deviennent des 301 vers le parent.
    before_paths = await _snapshot_paths(db, [node.id]) if was_published else {}
    for item in subtree:
        # Statut d'avant archivage : la restauration le remet tel quel.
        item.archived_from_status = item.status
        item.status = "archived"
    await db.flush()
    if was_published and node.node_type in PUBLIC_TYPES:
        for lang, previous in before_paths.items():
            nodes, slugs = await _tree_state(db, lang)
            target = (
                f"/{lang}/services"
                if node.parent_id is None
                else _path(nodes, slugs, node.parent_id, lang)
            )
            old_path = previous.get(node.id)
            if not old_path or not target:
                continue
            existing = (
                await db.execute(select(Redirect).where(Redirect.old_path == old_path))
            ).scalar_one_or_none()
            if existing is None:
                db.add(
                    Redirect(
                        entity_type="node",
                        entity_id=node.id,
                        lang=lang,
                        old_path=old_path,
                        target_path=target,
                        status_code=301,
                        auto_generated=True,
                    )
                )
            else:
                existing.target_path = target

    await audit(
        db,
        request=request,
        ctx=ctx,
        action="tree.delete",
        entity_type="node",
        entity_id=node.id,
        before={"source_key": node.source_key, "node_type": node.node_type},
        after={"archived": True, "cascade": len(children)},
    )
    await db.commit()


@router.post("/tree/{node_id}/restore")
async def admin_restore_node(
    node_id: uuid.UUID,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require(MODULE, "delete"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Restaure un nœud archivé : statut d'avant, ancre et URL d'origine.

    La suppression logique note le statut d'avant dans `archived_from_status` :
    un nœud publié redevient publié, un brouillon reste brouillon. La
    descendance archivée par cascade est restaurée avec lui. Les redirections
    301 créées à la suppression sont supprimées, ce qui rend l'ancienne URL
    publique répondante ; aucune ancre n'est régénérée.
    """
    node = await _load_node(db, node_id)
    if node.status != "archived":
        raise ApiError(409, "CONFLICT", "Ce nœud n'est pas archivé : rien à restaurer.")
    admin = bool(ADMIN_ROLES.intersection(ctx.role_codes))
    if node.node_type in PUBLIC_TYPES and not admin:
        raise ApiError(
            403,
            "FORBIDDEN",
            "Seul un administrateur peut restaurer une famille ou un domaine.",
        )
    if node.parent_id is not None:
        parent = (
            await db.execute(select(ContentNode).where(ContentNode.id == node.parent_id))
        ).scalar_one_or_none()
        if parent is not None and parent.status == "archived":
            raise ApiError(
                409,
                "CONFLICT",
                "Le parent de ce nœud est archivé : restaurez-le d'abord.",
            )

    # Le sous-arbre est lu archivé compris : une cascade archive toute la
    # descendance, y compris des nœuds déjà archivés auparavant.
    subtree = await _subtree(db, node.id, include_archived=True)
    archived = [item for item in subtree if item.status == "archived"]
    for item in archived:
        item.status = item.archived_from_status or "draft"
        item.archived_from_status = None
    await db.flush()

    # Retire les 301 de suppression : l'ancien chemin répond de nouveau.
    restored_ids = [item.id for item in subtree]
    removed = 0
    for lang in LANGS:
        nodes, slugs = await _tree_state(db, lang)
        paths = {
            path for item in subtree if (path := _path(nodes, slugs, item.id, lang)) is not None
        }
        if not paths:
            continue
        rows = (
            await db.execute(
                select(Redirect).where(
                    Redirect.entity_type == "node",
                    Redirect.entity_id.in_(restored_ids),
                    Redirect.old_path.in_(paths),
                )
            )
        ).scalars()
        for row in rows:
            await db.delete(row)
            removed += 1

    await audit(
        db,
        request=request,
        ctx=ctx,
        action="tree.restore",
        entity_type="node",
        entity_id=node.id,
        before={"archived": len(archived)},
        after={"status": node.status, "restored": len(subtree), "redirects_removed": removed},
    )
    await db.commit()
    return await _detail(db, node)


# ---------------------------------------------------------------- traductions --


async def _snapshot(
    db: AsyncSession,
    *,
    node_id: uuid.UUID,
    lang: str,
    author_id: uuid.UUID,
) -> int:
    """Archive l'état courant de la traduction ; retourne le nouveau numéro."""
    row = (
        await db.execute(
            select(EntityTranslation).where(
                EntityTranslation.entity_type == "node",
                EntityTranslation.entity_id == node_id,
                EntityTranslation.lang == lang,
            )
        )
    ).scalar_one_or_none()
    last = (
        await db.execute(
            select(func.max(ContentVersion.version)).where(
                ContentVersion.entity_type == "node",
                ContentVersion.entity_id == node_id,
                ContentVersion.lang == lang,
            )
        )
    ).scalar_one()
    version = int(last or 0) + 1
    db.add(
        ContentVersion(
            entity_type="node",
            entity_id=node_id,
            lang=lang,
            version=version,
            data=dict(row.data) if row is not None else {},
            created_by=author_id,
        )
    )
    return version


@router.put("/content/{node_type}/{node_id}/translation/{lang}")
async def admin_put_node_translation(
    node_type: str,
    node_id: uuid.UUID,
    lang: str,
    payload: NodeTranslationWrite,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require(MODULE, "edit"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Écrit le brouillon d'une langue ; l'ancre publique suit les règles admin."""
    _check_node_type(node_type)
    if lang not in LANGS:
        raise ApiError(422, "VALIDATION_ERROR", f"Langue non gérée : {lang}.")
    check_lang(ctx, MODULE, "edit", lang)
    node = await _load_node(db, node_id)
    row = (
        await db.execute(
            select(EntityTranslation).where(
                EntityTranslation.entity_type == "node",
                EntityTranslation.entity_id == node.id,
                EntityTranslation.lang == lang,
            )
        )
    ).scalar_one_or_none()

    if payload.expected_version is not None:
        last = (
            await db.execute(
                select(func.max(ContentVersion.version)).where(
                    ContentVersion.entity_type == "node",
                    ContentVersion.entity_id == node.id,
                    ContentVersion.lang == lang,
                )
            )
        ).scalar_one()
        if int(last or 0) != payload.expected_version:
            raise ApiError(
                409,
                "CONFLICT",
                "La traduction a changé depuis votre dernier chargement : rechargez-la.",
            )

    old_slug = row.slug if row is not None else None
    requested_slug = (payload.data.slug or "").strip()
    if requested_slug and not old_slug:
        requested_slug = await unique_slug(
            db, entity_type="node", lang=lang, base=requested_slug, exclude_id=node.id
        )
    slug_changed = bool(requested_slug) and requested_slug != old_slug
    if (
        slug_changed
        and old_slug
        and node.node_type in PUBLIC_TYPES
        and not ADMIN_ROLES.intersection(ctx.role_codes)
    ):
        raise ApiError(
            403,
            "FORBIDDEN",
            "Seul un administrateur peut changer l'ancre d'une famille ou d'un domaine.",
        )

    # Une famille renommée déplace l'URL de tous ses domaines : on capture les
    # chemins d'avant mutation, on écrit, puis on redirige chaque ancien chemin
    # (une seule langue : celle de la traduction modifiée).
    subtree = [item.id for item in await _subtree(db, node.id)] if slug_changed else []
    before_paths = await _snapshot_paths(db, subtree, langs=(lang,)) if subtree else {}
    await _snapshot(db, node_id=node.id, lang=lang, author_id=ctx.user.id)
    await write_translation(
        db,
        entity_type="node",
        entity_id=node.id,
        lang=lang,
        data=payload.data.model_dump(exclude_none=True),
        slug=requested_slug or None,
        published=False,
    )
    if subtree:
        await db.flush()
        await _write_redirects(db, affected=subtree, before=before_paths)
    await audit(
        db,
        request=request,
        ctx=ctx,
        action="tree.translation",
        entity_type="node",
        entity_id=node.id,
        before={"slug": old_slug},
        after={"slug": requested_slug or old_slug, "lang": lang},
    )
    await db.commit()
    return await _detail(db, node)


@router.get("/content/{node_type}/{node_id}/versions")
async def admin_list_node_versions(
    node_type: str,
    node_id: uuid.UUID,
    ctx: Annotated[AuthContext, Depends(require(MODULE, "view"))],
    db: Annotated[AsyncSession, Depends(get_session)],
    lang: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    """Historique des révisions d'un nœud, auteur et données comprises."""
    _check_node_type(node_type)
    await _load_node(db, node_id)
    statement = (
        select(ContentVersion, User.display_name)
        .outerjoin(User, User.id == ContentVersion.created_by)
        .where(
            ContentVersion.entity_type == "node",
            ContentVersion.entity_id == node_id,
        )
        .order_by(ContentVersion.version.desc())
    )
    if lang:
        statement = statement.where(ContentVersion.lang == lang)
    rows = (await db.execute(statement)).all()
    return [
        {
            "id": version.id,
            "entity_type": version.entity_type,
            "entity_id": version.entity_id,
            "lang": version.lang,
            "version_num": version.version,
            "author_name": author,
            "created_at": version.created_at,
            "data": version.data,
        }
        for version, author in rows
    ]


@router.post("/content/{node_type}/{node_id}/restore/{version_id}")
async def admin_restore_node_version(
    node_type: str,
    node_id: uuid.UUID,
    version_id: uuid.UUID,
    request: Request,
    ctx: Annotated[AuthContext, Depends(require(MODULE, "edit"))],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Restaure une version dans le brouillon (l'état courant est archivé)."""
    _check_node_type(node_type)
    node = await _load_node(db, node_id)
    version = (
        await db.execute(
            select(ContentVersion).where(
                ContentVersion.id == version_id,
                ContentVersion.entity_type == "node",
                ContentVersion.entity_id == node.id,
            )
        )
    ).scalar_one_or_none()
    if version is None:
        raise ApiError(404, "CONTENT_NOT_FOUND", "Version introuvable pour ce nœud.")
    check_lang(ctx, MODULE, "edit", version.lang)
    await _snapshot(db, node_id=node.id, lang=version.lang, author_id=ctx.user.id)
    await write_translation(
        db,
        entity_type="node",
        entity_id=node.id,
        lang=version.lang,
        data=dict(version.data),
        slug=None,
        published=False,
    )
    await audit(
        db,
        request=request,
        ctx=ctx,
        action="tree.restore",
        entity_type="node",
        entity_id=node.id,
        after={"version": version.version, "lang": version.lang},
    )
    await db.commit()
    return await _detail(db, node)
