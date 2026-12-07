"""Lecture publique du contenu — EF-101..108, EF-201..204 (doc 08 §2).

Toutes les fonctions renvoient des structures prêtes pour JSON (dicts), avec
le repli de langue explicite `is_fallback` : la traduction demandée est
utilisée si elle existe et est publiée, sinon la langue par défaut.

Aucune écriture : ces helpers ne font que lire les tables de contenu.
"""

from __future__ import annotations

import base64
import logging
import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import config
from app.core.errors import ApiError
from app.models.content import (
    Category,
    ContentNode,
    InterventionType,
    Page,
    PageSection,
    Publication,
    Sector,
)
from app.models.i18n import EntityTranslation, Language, Redirect
from app.models.partners import PARTNER_CATEGORIES, Partner
from app.models.site import Office, SiteSetting, TeamMember
from app.services import featured as featured_service
from app.services.site_settings import read_setting

logger = logging.getLogger(__name__)

DEFAULT_LANG = "fr"
SEARCH_LIMIT = 12


# ------------------------------------------------------------------ langues ---


async def resolve_lang(session: AsyncSession, lang: str | None) -> tuple[str, str]:
    """(langue demandée, langue par défaut) ; `UNKNOWN_LANG` si inactive."""
    default = (
        await session.execute(select(Language.code).where(Language.is_default.is_(True)))
    ).scalar_one_or_none() or DEFAULT_LANG
    if lang is None:
        return default, default
    active = (
        await session.execute(
            select(Language.code).where(Language.code == lang, Language.is_active.is_(True))
        )
    ).scalar_one_or_none()
    if active is None:
        raise ApiError(422, "UNKNOWN_LANG", f"Langue inconnue ou inactive : {lang}.")
    return lang, default


async def resolve_redirect(
    session: AsyncSession, old_path: str, lang: str | None = None
) -> str | None:
    """Vérifie si `old_path` correspond à une ligne de la table `redirects`.

    Tente d'abord avec le préfixe de langue (ex. `/fr/ancien-slug`), puis sans.
    Retourne le `target_path` si trouvé, `None` sinon.
    """
    candidates: list[str] = []
    if lang:
        candidates.append(f"/{lang}{old_path}")
    candidates.append(old_path)

    for candidate in candidates:
        row = (
            await session.execute(
                select(Redirect).where(Redirect.old_path == candidate)
            )
        ).scalar_one_or_none()
        if row is not None:
            return row.target_path
    return None


async def active_languages(session: AsyncSession) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            select(Language).where(Language.is_active.is_(True)).order_by(Language.sort_order)
        )
    ).scalars()
    return [
        {
            "code": row.code,
            "label": row.label,
            "direction": row.direction,
            "is_default": row.is_default,
        }
        for row in rows
    ]


# --------------------------------------------------------------- traductions ---


async def _translations(
    session: AsyncSession,
    *,
    entity_type: str,
    entity_ids: Sequence[uuid.UUID],
    langs: Sequence[str],
) -> dict[uuid.UUID, dict[str, EntityTranslation]]:
    if not entity_ids:
        return {}
    rows = (
        await session.execute(
            select(EntityTranslation).where(
                EntityTranslation.entity_type == entity_type,
                EntityTranslation.entity_id.in_(entity_ids),
                EntityTranslation.lang.in_(langs),
            )
        )
    ).scalars()
    result: dict[uuid.UUID, dict[str, EntityTranslation]] = {}
    for row in rows:
        result.setdefault(row.entity_id, {})[row.lang] = row
    return result


def _pick(
    translations: dict[str, EntityTranslation],
    lang: str,
    default_lang: str,
) -> tuple[EntityTranslation | None, bool]:
    """Traduction demandée si elle a **déjà été publiée**, sinon repli.

    La publication fige `published_data` : une édition ultérieure passe la
    traduction en brouillon mais le public continue de servir la dernière
    version publiée. Le repli sur la langue par défaut n'intervient que si la
    langue demandée n'a **jamais** été publiée — jamais pour remplacer une
    langue qui a une version en ligne (fuite ou mélange de langues).
    """
    chosen = translations.get(lang)
    if chosen is not None and chosen.published_data is not None:
        return chosen, False
    fallback = translations.get(default_lang)
    if fallback is not None and fallback.published_data is not None:
        return fallback, True
    return None, False


def _published(
    translations: dict[str, EntityTranslation],
) -> dict[str, EntityTranslation]:
    """Traductions ayant une version publiée (`published_data` non nul)."""
    return {code: row for code, row in translations.items() if row.published_data is not None}


def _text(translation: EntityTranslation | None, key: str, default: str = "") -> str:
    """Champ de la **version publiée** (jamais le brouillon `data`)."""
    if translation is None or translation.published_data is None:
        return default
    value = translation.published_data.get(key)
    return str(value) if value is not None else default


def _localized(translation: EntityTranslation | None, key: str, fallback: bool) -> dict[str, Any]:
    return {"value": _text(translation, key), "is_fallback": fallback}


def _slug(translation: EntityTranslation | None) -> str:
    if translation is None or translation.slug is None:
        return ""
    return translation.slug


# ------------------------------------------------------------------- arbre ----


async def _nodes(
    session: AsyncSession, *, lang: str, default_lang: str
) -> tuple[list[dict[str, Any]], dict[uuid.UUID, dict[str, Any]]]:
    """Nœuds publiés (famille → domaine → groupe → prestation) et index par id."""
    rows = (
        await session.execute(
            select(ContentNode)
            .where(ContentNode.status == "published")
            .order_by(ContentNode.position, ContentNode.source_key)
        )
    ).scalars()
    nodes = list(rows)
    translations = await _translations(
        session,
        entity_type="node",
        entity_ids=[node.id for node in nodes],
        langs=(lang, default_lang),
    )

    # Un parent désactivé (statut ≠ publié) retire toute sa descendance : sans
    # ce filtre, un enfant publié dont le parent ne l'est plus remonterait
    # comme racine de l'arbre public.
    graph = {
        row.id: (row.parent_id, row.status)
        for row in (
            await session.execute(select(ContentNode.id, ContentNode.parent_id, ContentNode.status))
        ).all()
    }
    visible_cache: dict[uuid.UUID, bool] = {}

    def _visible(node_id: uuid.UUID) -> bool:
        if node_id in visible_cache:
            return visible_cache[node_id]
        chain: list[uuid.UUID] = []
        current: uuid.UUID | None = node_id
        result = True
        while current is not None:
            parent, status = graph.get(current, (None, None))
            if status != "published" or current in chain:
                result = False
                break
            chain.append(current)
            current = parent
        for item in chain:
            visible_cache[item] = result
        return result

    nodes = [node for node in nodes if _visible(node.id)]

    by_id: dict[uuid.UUID, dict[str, Any]] = {}
    for node in nodes:
        chosen, is_fallback = _pick(translations.get(node.id, {}), lang, default_lang)
        by_id[node.id] = {
            "id": node.id,
            "source_key": node.source_key,
            "node_type": node.node_type,
            "parent_id": node.parent_id,
            "position": node.position,
            "slug": _slug(chosen),
            "title": _text(chosen, "title"),
            "tagline": (
                chosen.published_data.get("tagline")
                if chosen is not None and chosen.published_data is not None
                else None
            ),
            "intro": _text(chosen, "intro"),
            "is_fallback": is_fallback,
            "children": [],
        }

    roots: list[dict[str, Any]] = []
    for item in by_id.values():
        parent = by_id.get(item["parent_id"]) if item["parent_id"] is not None else None
        if parent is None:
            roots.append(item)
        else:
            parent["children"].append(item)
    return roots, by_id


def _prestation(node: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": node["id"],
        "source_key": node["source_key"],
        "slug": node["slug"],
        "title": node["title"],
        "is_fallback": node["is_fallback"],
    }


def _group(node: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": node["id"],
        "source_key": node["source_key"],
        "slug": node["slug"],
        "title": node["title"],
        "intro": node["intro"] or None,
        "is_fallback": node["is_fallback"],
        "services": [_prestation(child) for child in node["children"]],
    }


def _domain(node: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": node["id"],
        "source_key": node["source_key"],
        "slug": node["slug"],
        "title": node["title"],
        "intro": node["intro"] or None,
        "is_fallback": node["is_fallback"],
        "groups": [_group(child) for child in node["children"]],
    }


def _family(node: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": node["id"],
        "source_key": node["source_key"],
        "slug": node["slug"],
        "title": node["title"],
        "tagline": node["tagline"] or None,
        "intro": node["intro"] or None,
        "is_fallback": node["is_fallback"],
        "domains": [_domain(child) for child in node["children"]],
    }


async def services_tree(session: AsyncSession, *, lang: str, default_lang: str) -> dict[str, Any]:
    roots, _ = await _nodes(session, lang=lang, default_lang=default_lang)
    families = [_family(node) for node in roots if node["node_type"] == "family"]
    return {
        "lang": lang,
        "default_lang": default_lang,
        "alternate": {
            "fr": "/fr/services",
            "en": "/en/services",
        },
        "fallback": None,
        "families": families,
    }


async def _find_node(
    session: AsyncSession,
    *,
    slug: str,
    node_type: str,
    lang: str,
    default_lang: str,
) -> dict[str, Any]:
    _, by_id = await _nodes(session, lang=lang, default_lang=default_lang)
    for node in by_id.values():
        if node["node_type"] == node_type and node["slug"] == slug:
            return node
    raise ApiError(404, "CONTENT_NOT_FOUND", "Contenu introuvable.")


async def family_detail(
    session: AsyncSession, *, slug: str, lang: str, default_lang: str
) -> dict[str, Any]:
    node = await _find_node(
        session, slug=slug, node_type="family", lang=lang, default_lang=default_lang
    )
    return _family(node)


async def domain_detail(
    session: AsyncSession, *, slug: str, lang: str, default_lang: str
) -> dict[str, Any]:
    node = await _find_node(
        session, slug=slug, node_type="domain", lang=lang, default_lang=default_lang
    )
    parent = node["parent_id"]
    siblings = [
        item
        for item in (await _nodes(session, lang=lang, default_lang=default_lang))[1].values()
        if item["node_type"] == "domain" and item["parent_id"] == parent
    ]
    siblings.sort(key=lambda item: item["position"])
    index = next(
        (position for position, item in enumerate(siblings) if item["id"] == node["id"]), 0
    )
    previous = siblings[index - 1] if index > 0 else None
    following = siblings[index + 1] if index + 1 < len(siblings) else None
    return {
        "id": node["id"],
        "slug": node["slug"],
        "title": node["title"],
        "intro": {"value": node["intro"], "is_fallback": node["is_fallback"]},
        "prev": {"slug": previous["slug"], "title": previous["title"]} if previous else None,
        "next": {"slug": following["slug"], "title": following["title"]} if following else None,
        "groups": [_group(child) for child in node["children"]],
    }


# ------------------------------------------------------------------ secteurs --


async def sectors(session: AsyncSession, *, lang: str, default_lang: str) -> list[dict[str, Any]]:
    rows = (await session.execute(select(Sector).order_by(Sector.position))).scalars()
    items = list(rows)
    translations = await _translations(
        session,
        entity_type="sector",
        entity_ids=[item.id for item in items],
        langs=(lang, default_lang),
    )
    # Seuls les secteurs ayant au moins une version publiée sortent du public :
    # `approved` est un indicateur du cabinet, pas un critère de visibilité.
    items = [item for item in items if _published(translations.get(item.id, {}))]
    by_id: dict[uuid.UUID, dict[str, Any]] = {}
    for item in items:
        chosen, is_fallback = _pick(translations.get(item.id, {}), lang, default_lang)
        by_id[item.id] = {
            "id": item.id,
            "code": item.code,
            "kind": item.kind,
            "slug": _slug(chosen),
            "title": _text(chosen, "title"),
            "intro": _text(chosen, "intro") or None,
            "approved": item.approved,
            "subcategories": [],
        }
    roots: list[dict[str, Any]] = []
    for item in items:
        current = by_id[item.id]
        if item.parent_id is None:
            roots.append(current)
        elif item.parent_id in by_id:
            by_id[item.parent_id]["subcategories"].append(current)
    return roots


# ------------------------------------------------------------- interventions --


async def intervention_types(
    session: AsyncSession, *, lang: str, default_lang: str
) -> list[dict[str, Any]]:
    rows = (
        await session.execute(select(InterventionType).order_by(InterventionType.sort_order))
    ).scalars()
    items = list(rows)
    translations = await _translations(
        session,
        entity_type="interventiontype",
        entity_ids=[item.id for item in items],
        langs=(lang, default_lang),
    )
    items = [item for item in items if _published(translations.get(item.id, {}))]
    result: list[dict[str, Any]] = []
    for item in items:
        chosen, _ = _pick(translations.get(item.id, {}), lang, default_lang)
        result.append(
            {
                "id": item.id,
                "code": item.code,
                "slug": _slug(chosen),
                "title": _text(chosen, "title"),
                "intro": _text(chosen, "intro"),
                "signature": _text(chosen, "signature"),
                "sort_order": item.sort_order,
            }
        )
    return result


# -------------------------------------------------------------------- bureau --


async def offices(session: AsyncSession, *, lang: str, default_lang: str) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            select(Office).where(Office.is_active.is_(True)).order_by(Office.position)
        )
    ).scalars()
    items = list(rows)
    translations = await _translations(
        session,
        entity_type="office",
        entity_ids=[item.id for item in items],
        langs=(lang, default_lang),
    )
    result: list[dict[str, Any]] = []
    for item in items:
        chosen, _ = _pick(translations.get(item.id, {}), lang, default_lang)
        address_lines = (
            chosen.published_data.get("address_lines", [])
            if chosen is not None and chosen.published_data is not None
            else []
        )
        result.append(
            {
                "id": item.id,
                "code": item.code,
                "is_headquarters": item.is_headquarters,
                "is_active": item.is_active,
                "phone_fixed": item.phone_fixed,
                "phone_mobile": item.phone_mobile,
                "email": item.email,
                "map_url": item.map_url,
                "name": _text(chosen, "name"),
                "address_lines": address_lines,
                "city": _text(chosen, "city"),
            }
        )
    return result


# -------------------------------------------------------------------- équipe --


async def team(session: AsyncSession, *, lang: str, default_lang: str) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            select(TeamMember).where(TeamMember.is_active.is_(True)).order_by(TeamMember.position)
        )
    ).scalars()
    items = list(rows)
    translations = await _translations(
        session,
        entity_type="team_member",
        entity_ids=[item.id for item in items],
        langs=(lang, default_lang),
    )
    result: list[dict[str, Any]] = []
    for item in items:
        chosen, _ = _pick(translations.get(item.id, {}), lang, default_lang)
        result.append(
            {
                "id": item.id,
                "code": item.code,
                "is_founder": item.is_founder,
                "is_active": item.is_active,
                "full_name": _text(chosen, "full_name"),
                "role": _text(chosen, "role"),
                "bio": _text(chosen, "bio") or None,
                "photo_url": None,
                "email": item.email,
                "linkedin_url": item.linkedin_url,
            }
        )
    return result


# -------------------------------------------------------------- publications --


RELATED_LIMIT = 3
DEMO_PUBLICATION_PREFIX = "pub-"


def _publication_rows(*, include_demo: bool = False) -> Any:
    """Publications publiées ; démonstration exclue par défaut.

    Le seed `--with-demo` marque ses publications (`source_key` `pub-N`) et
    active le réglage `features.demo_content` : en développement, la liste peut
    alors les servir pour éprouver la pagination avec l'API. En production le
    réglage est ignoré, et le préfixe reste un second verrou : une démo publiée
    par erreur ne fuit ni dans la liste, ni dans la recherche, ni dans les
    publications liées.
    """
    conditions = [Publication.status == "published"]
    if not include_demo:
        conditions.append(
            or_(
                Publication.source_key.is_(None),
                Publication.source_key.not_like(f"{DEMO_PUBLICATION_PREFIX}%"),
            )
        )
    stmt = (
        select(Publication, Category.code)
        .outerjoin(Category, Category.id == Publication.category_id)
        .where(*conditions)
    )
    return stmt.order_by(Publication.published_at.desc().nulls_last(), Publication.id)


async def _include_demo(session: AsyncSession) -> bool:
    """Vrai en développement quand le seed de démonstration l'a activé.

    Jamais en production : l'environnement prime sur le réglage.
    """
    if config.get_settings().is_production:
        return False
    return bool(await read_setting(session, "features", "demo_content", False))


async def _publication_translations(
    session: AsyncSession, publications: Sequence[Publication], langs: Sequence[str]
) -> dict[uuid.UUID, dict[str, EntityTranslation]]:
    return await _translations(
        session,
        entity_type="publication",
        entity_ids=[publication.id for publication in publications],
        langs=langs,
    )


async def _publication_langs(session: AsyncSession, *langs: str) -> tuple[str, ...]:
    """Langues servies : langues actives + celles de la requête, sans doublon."""
    active = (
        await session.execute(select(Language.code).where(Language.is_active.is_(True)))
    ).scalars()
    return tuple(dict.fromkeys([*active, *langs]))


def _publication_category(publication: Publication, category_code: str | None) -> str:
    """Code de catégorie servi au public, `""` s'il est absent du référentiel.

    Une publication publiée dont la catégorie manque (ligne absente ou
    `category_id` nul) reste **visible** : la disparition silencieuse est
    interdite, le client applique son repli. L'anomalie est journalisée ici,
    avec l'identifiant, pour être corrigée en back-office.
    """
    if category_code:
        return category_code
    logger.warning(
        "publication %s publiée sans catégorie connue (category_id=%s) : "
        "servie avec category_unknown=true",
        publication.id,
        publication.category_id,
    )
    return ""


def _publication_slugs(translations: dict[str, EntityTranslation]) -> dict[str, str]:
    """Slugs publiés par langue — sélecteur de langue et `hreflang` sans 2e appel."""
    return {code: slug for code, row in _published(translations).items() if (slug := _slug(row))}


def _publication_summary(
    publication: Publication,
    category_code: str | None,
    translation: EntityTranslation | None,
    is_fallback: bool,
    slugs: dict[str, str],
    *,
    featured: bool = False,
) -> dict[str, Any]:
    code = _publication_category(publication, category_code)
    return {
        "id": publication.id,
        "featured": featured,
        "slug": _slug(translation),
        "slugs": slugs,
        "title": _text(translation, "title"),
        "excerpt": _text(translation, "excerpt") or None,
        "category_code": code,
        "category_unknown": not code,
        "published_at": publication.published_at,
        "cover_url": None,
        "is_fallback": is_fallback,
    }


def _related_publications(
    rows: Sequence[tuple[Publication, str | None]],
    translations: dict[uuid.UUID, dict[str, EntityTranslation]],
    *,
    current: Publication,
    category_code: str | None,
    lang: str,
    default_lang: str,
    featured_id: uuid.UUID | None,
) -> list[dict[str, Any]]:
    """Jusqu'à 3 publications publiées de la même catégorie, hors la courante.

    `rows` est déjà filtré (publiées, hors démonstration) et trié du plus récent
    au plus ancien : le bloc « publications liées » suit cet ordre. Une
    publication dont la traduction demandée n'existe pas est écartée (pas de
    carte vide) ; une catégorie inconnue n'a pas de liées.
    """
    if not category_code:
        return []
    related: list[dict[str, Any]] = []
    for publication, code in rows:
        if publication.id == current.id or code != category_code:
            continue
        by_lang = translations.get(publication.id, {})
        chosen, is_fallback = _pick(by_lang, lang, default_lang)
        if chosen is None:
            continue
        published = _published(by_lang)
        item = _publication_summary(
            publication,
            code,
            chosen,
            is_fallback,
            _publication_slugs(by_lang),
            featured=publication.id == featured_id,
        )
        item["titles"] = {card_lang: _text(row, "title") for card_lang, row in published.items()}
        item["excerpts"] = {
            card_lang: _text(row, "excerpt") for card_lang, row in published.items()
        }
        related.append(item)
        if len(related) >= RELATED_LIMIT:
            break
    return related


def _decode_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        return int(base64.urlsafe_b64decode(padded.encode()).decode())
    except (ValueError, UnicodeDecodeError) as exc:
        raise ApiError(422, "VALIDATION_ERROR", "Curseur invalide.") from exc


def _encode_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(str(offset).encode()).decode().rstrip("=")


async def publications(
    session: AsyncSession,
    *,
    lang: str,
    default_lang: str,
    cursor: str | None,
    limit: int,
    category: str | None,
) -> dict[str, Any]:
    offset = _decode_cursor(cursor)
    featured_id = await featured_service.featured_publication_id(session)
    stmt = _publication_rows(include_demo=await _include_demo(session))
    if category is not None:
        stmt = stmt.where(Category.code == category)
    rows = list((await session.execute(stmt.offset(offset).limit(limit + 1))).all())

    has_more = len(rows) > limit
    rows = rows[:limit]
    entities = [row[0] for row in rows]
    translations = await _publication_translations(
        session, entities, await _publication_langs(session, lang, default_lang)
    )

    items: list[dict[str, Any]] = []
    for publication, category_code in rows:
        by_lang = translations.get(publication.id, {})
        chosen, is_fallback = _pick(by_lang, lang, default_lang)
        if chosen is None:
            continue
        items.append(
            _publication_summary(
                publication,
                category_code,
                chosen,
                is_fallback,
                _publication_slugs(by_lang),
                featured=publication.id == featured_id,
            )
        )
    return {
        "items": items,
        "next_cursor": _encode_cursor(offset + limit) if has_more else None,
    }


async def publication_detail(
    session: AsyncSession,
    *,
    slug: str,
    lang: str,
    default_lang: str,
    all_langs: bool = False,
) -> dict[str, Any]:
    """Détail d'une publication, par n'importe lequel de ses slugs publiés.

    `all_langs` sert toutes les langues publiées (cartes `titles`, `slugs`,
    `bodies`, `authors`) : le client n'a plus besoin de deux appels. Les champs
    scalaires restent ceux de la langue demandée (`lang`), donc la réponse d'un
    client existant ne change pas. `related` accompagne toujours le détail.
    """
    featured_id = await featured_service.featured_publication_id(session)
    rows = list(
        (await session.execute(_publication_rows(include_demo=await _include_demo(session)))).all()
    )
    entities = [row[0] for row in rows]
    translations = await _publication_translations(
        session, entities, await _publication_langs(session, lang, default_lang)
    )

    for publication, category_code in rows:
        by_lang = translations.get(publication.id, {})
        chosen, is_fallback = _pick(by_lang, lang, default_lang)
        if chosen is None:
            continue
        if all_langs:
            # Le slug identifie la publication dans n'importe quelle langue publiée.
            if not any(_slug(row) == slug for row in _published(by_lang).values()):
                continue
        elif chosen.slug != slug:
            continue
        summary = _publication_summary(
            publication,
            category_code,
            chosen,
            is_fallback,
            _publication_slugs(by_lang),
            featured=publication.id == featured_id,
        )
        summary["body"] = _localized(chosen, "body", is_fallback)
        summary["author_name"] = _text(chosen, "author_name") or None
        if all_langs:
            published = _published(by_lang)
            summary["titles"] = {code: _text(row, "title") for code, row in published.items()}
            summary["bodies"] = {code: _text(row, "body") for code, row in published.items()}
            summary["excerpts"] = {code: _text(row, "excerpt") for code, row in published.items()}
            summary["authors"] = {
                code: author
                for code, row in published.items()
                if (author := _text(row, "author_name"))
            }
        summary["related"] = _related_publications(
            rows,
            translations,
            current=publication,
            category_code=category_code,
            lang=lang,
            default_lang=default_lang,
            featured_id=featured_id,
        )
        return summary
    raise ApiError(404, "CONTENT_NOT_FOUND", "Publication introuvable.")


# --------------------------------------------------------------------- pages --


async def page_detail(
    session: AsyncSession, *, key: str, lang: str, default_lang: str
) -> dict[str, Any]:
    page = (await session.execute(select(Page).where(Page.page_key == key))).scalar_one_or_none()
    if page is None:
        raise ApiError(404, "CONTENT_NOT_FOUND", "Page introuvable.")

    page_translations = await _translations(
        session,
        entity_type="page",
        entity_ids=[page.id],
        langs=("fr", "en"),
    )
    chosen_page, title_fallback = _pick(page_translations.get(page.id, {}), lang, default_lang)
    if chosen_page is None:
        # Aucune traduction publiée (ni demandée, ni par défaut) : la page
        # n'existe pas côté public, même si la ligne `pages` existe.
        raise ApiError(404, "CONTENT_NOT_FOUND", "Page introuvable.")
    page_langs = _published(page_translations.get(page.id, {}))

    sections = list(
        (
            await session.execute(
                select(PageSection)
                .where(PageSection.page_id == page.id, PageSection.is_active.is_(True))
                .order_by(PageSection.position)
            )
        ).scalars()
    )
    section_translations = await _translations(
        session,
        entity_type="page_section",
        entity_ids=[section.id for section in sections],
        langs=("fr", "en"),
    )
    rendered_sections: list[dict[str, Any]] = []
    for section in sections:
        # Langue par langue : une section dont aucune traduction n'est publiée
        # n'est pas rendue du tout.
        by_lang = _published(section_translations.get(section.id, {}))
        if not by_lang:
            continue
        rendered_sections.append(
            {
                "id": section.id,
                "section_type": section.section_type,
                "source_key": section.source_key,
                "position": section.position,
                "is_active": section.is_active,
                "config": section.config,
                "data": {
                    code: dict(translation.published_data or {})
                    for code, translation in by_lang.items()
                },
            }
        )

    return {
        "id": page.id,
        "page_key": page.page_key,
        "template": page.template,
        "is_in_nav": page.is_in_nav,
        "nav_position": page.nav_position,
        "is_system": page.is_system,
        "status": page.status,
        "banners_pending": page.banners_pending,
        "revision": page.revision,
        "title": {
            "value": _text(chosen_page, "title"),
            "is_fallback": title_fallback,
        },
        "titles": {code: _text(translation, "title") for code, translation in page_langs.items()},
        "nav_label": {
            code: _text(translation, "nav_label") for code, translation in page_langs.items()
        },
        "intro": {code: _text(translation, "intro") for code, translation in page_langs.items()},
        "seo_title": {
            code: _text(translation, "seo_title") for code, translation in page_langs.items()
        },
        "seo_description": {
            code: _text(translation, "seo_description") for code, translation in page_langs.items()
        },
        "slugs": {code: (translation.slug or "") for code, translation in page_langs.items()},
        "section_count": len(rendered_sections),
        "sections": rendered_sections,
    }


def _partner_category(by_lang: dict[str, EntityTranslation]) -> str | None:
    """Catégorie publiée d'un partenaire, dans la liste fermée.

    La catégorie n'est pas traduite : elle est écrite dans les données de
    chaque langue du partenaire. On lit la première version publiée qui en
    porte une (FR d'abord), et une valeur hors liste est ignorée — le
    partenaire reste visible, non classé.
    """
    for code in ("fr", "en"):
        row = by_lang.get(code)
        if row is None or row.published_data is None:
            continue
        value = row.published_data.get("category")
        if value in PARTNER_CATEGORIES:
            return str(value)
    return None


async def partner_categories(session: AsyncSession) -> dict[str, Any]:
    """Catégories de partenaires représentées, une catégorie vide exclue.

    Seules les catégories comptant au moins un partenaire visible sont
    renvoyées : le client n'affiche jamais une puce qui mène à une liste vide.
    L'ordre suit le réglage `partners` / `categories` (éditable dans les
    Paramètres), sinon la liste fermée de référence.
    """
    configured = await read_setting(session, "partners", "categories", list(PARTNER_CATEGORIES))
    order = [
        code
        for code in (configured if isinstance(configured, list) else PARTNER_CATEGORIES)
        if code in PARTNER_CATEGORIES
    ]

    partners = list(
        (await session.execute(select(Partner).where(Partner.is_active.is_(True)))).scalars()
    )
    translations = await _translations(
        session,
        entity_type="partner",
        entity_ids=[partner.id for partner in partners],
        langs=("fr", "en"),
    )
    counts: dict[str, int] = {}
    for partner in partners:
        by_lang = _published(translations.get(partner.id, {}))
        if not by_lang:
            continue
        category = _partner_category(by_lang)
        if category is not None:
            counts[category] = counts.get(category, 0) + 1

    return {
        "items": [
            {"code": code, "count": counts[code]} for code in order if counts.get(code, 0) > 0
        ]
    }


async def partners_list(session: AsyncSession, *, lang: str, default_lang: str) -> dict[str, Any]:
    """Partenaires actifs triés par position, avec repli de langue explicite."""
    partners = list(
        (
            await session.execute(
                select(Partner)
                .where(Partner.is_active.is_(True))
                .order_by(Partner.position, Partner.source_key)
            )
        ).scalars()
    )
    translations = await _translations(
        session,
        entity_type="partner",
        entity_ids=[partner.id for partner in partners],
        langs=("fr", "en"),
    )
    items: list[dict[str, Any]] = []
    for partner in partners:
        # Un partenaire sans aucune traduction publiée reste hors du public.
        by_lang = _published(translations.get(partner.id, {}))
        if not by_lang:
            continue
        _, fallback = _pick(by_lang, lang, default_lang)
        items.append(
            {
                "id": partner.id,
                "code": partner.source_key,
                "logo_media_id": partner.logo_media_id,
                "website_url": partner.website_url,
                "position": partner.position,
                "is_active": partner.is_active,
                "category": _partner_category(by_lang),
                "is_fallback": fallback,
                "translations": {
                    code: {
                        # Le nom publié fait foi ; la colonne `name` n'est
                        # qu'un repli pour les lignes antérieures au workflow.
                        "name": _text(translation, "name") or partner.name,
                        "description": _text(translation, "description") or None,
                    }
                    for code, translation in by_lang.items()
                },
            }
        )
    return {"items": items}


# ---------------------------------------------------------------- paramètres --


async def public_settings(session: AsyncSession, *, lang: str, default_lang: str) -> dict[str, Any]:
    settings = list((await session.execute(select(SiteSetting))).scalars())
    values: dict[tuple[str, str], Any] = {}
    for setting in settings:
        values[(setting.group_key, setting.setting_key)] = setting.value

    legal_name = values.get(("identity", "legal_name"), {})
    if isinstance(legal_name, dict):
        legal_name = legal_name.get("value", "")

    headquarters = (
        await session.execute(
            select(Office)
            .where(Office.is_active.is_(True), Office.is_headquarters.is_(True))
            .limit(1)
        )
    ).scalar_one_or_none()
    office_payload: dict[str, Any] = {}
    if headquarters is not None:
        translations = await _translations(
            session,
            entity_type="office",
            entity_ids=[headquarters.id],
            langs=(lang, default_lang),
        )
        chosen, _ = _pick(translations.get(headquarters.id, {}), lang, default_lang)
        lines = (
            chosen.published_data.get("address_lines", [])
            if chosen is not None and chosen.published_data is not None
            else []
        )
        office_payload = {
            "email": headquarters.email or "",
            "phone_fixed": headquarters.phone_fixed or "",
            "phone_mobile": headquarters.phone_mobile or "",
            "city": _text(chosen, "city"),
            "address": ", ".join(str(line) for line in lines) if lines else None,
        }

    return {
        "legal_name": str(legal_name or ""),
        "tagline": "",
        "email": office_payload.get("email", ""),
        "phone_fixed": office_payload.get("phone_fixed", ""),
        "phone_mobile": office_payload.get("phone_mobile", ""),
        "city": office_payload.get("city", ""),
        "address": office_payload.get("address"),
        "socials": {},
        "seo_default": {},
    }


# ---------------------------------------------------------------- recherche ---


def _href(entity_type: str, lang: str, slug: str, parents: Sequence[str] = ()) -> str:
    if entity_type == "publication":
        return f"/{lang}/publications/{slug}"
    if entity_type == "sector":
        root = "secteurs" if lang == "fr" else "sectors"
        return f"/{lang}/{root}/{slug}"
    if entity_type == "interventiontype":
        return f"/{lang}/interventions/{slug}"
    if entity_type == "family":
        return f"/{lang}/services/{slug}"
    if entity_type == "domain":
        return f"/{lang}/services/{'/'.join([*parents, slug])}"
    return f"/{lang}/services/{'/'.join([*parents, slug])}"


async def search(
    session: AsyncSession, *, query: str, lang: str, default_lang: str
) -> dict[str, Any]:
    needle = query.casefold()
    hits: list[dict[str, Any]] = []

    roots, by_id = await _nodes(session, lang=lang, default_lang=default_lang)

    def parent_slugs(node: dict[str, Any]) -> list[str]:
        slugs: list[str] = []
        current = by_id.get(node["parent_id"]) if node["parent_id"] is not None else None
        while current is not None:
            slugs.insert(0, current["slug"])
            current = by_id.get(current["parent_id"]) if current["parent_id"] is not None else None
        return slugs

    for node in by_id.values():
        if needle in str(node["title"]).casefold():
            hits.append(
                {
                    "entity_type": node["node_type"],
                    "entity_id": node["id"],
                    "title": node["title"],
                    "slug": node["slug"],
                    "href": _href(node["node_type"], lang, node["slug"], parent_slugs(node)),
                    "rank": 1.0 if str(node["title"]).casefold() == needle else 0.5,
                    "is_fallback": node["is_fallback"],
                }
            )

    for sector in await sectors(session, lang=lang, default_lang=default_lang):
        stack = [sector]
        while stack:
            current = stack.pop()
            stack.extend(current["subcategories"])
            if needle in str(current["title"]).casefold():
                hits.append(
                    {
                        "entity_type": "sector",
                        "entity_id": current["id"],
                        "title": current["title"],
                        "slug": current["slug"],
                        "href": _href("sector", lang, current["slug"]),
                        "rank": 1.0 if str(current["title"]).casefold() == needle else 0.5,
                        "is_fallback": False,
                    }
                )

    for intervention in await intervention_types(session, lang=lang, default_lang=default_lang):
        if needle in str(intervention["title"]).casefold():
            hits.append(
                {
                    "entity_type": "interventiontype",
                    "entity_id": intervention["id"],
                    "title": intervention["title"],
                    "slug": intervention["slug"],
                    "href": _href("interventiontype", lang, intervention["slug"]),
                    "rank": 1.0 if str(intervention["title"]).casefold() == needle else 0.5,
                    "is_fallback": False,
                }
            )

    rows = list(
        (await session.execute(_publication_rows(include_demo=await _include_demo(session)))).all()
    )
    entities = [row[0] for row in rows]
    translations = await _publication_translations(session, entities, (lang, default_lang))
    for publication, _category in rows:
        chosen, is_fallback = _pick(translations.get(publication.id, {}), lang, default_lang)
        title = _text(chosen, "title")
        if chosen is not None and needle in title.casefold():
            hits.append(
                {
                    "entity_type": "publication",
                    "entity_id": publication.id,
                    "title": title,
                    "slug": chosen.slug,
                    "href": _href("publication", lang, chosen.slug or ""),
                    "rank": 1.0 if title.casefold() == needle else 0.5,
                    "is_fallback": is_fallback,
                }
            )

    hits.sort(key=lambda hit: (-float(hit["rank"]), str(hit["title"])))
    return {
        "results": hits[:SEARCH_LIMIT],
        "message": "" if hits else "Aucun résultat.",
    }
