"""Tests de parité du seed — doc 06 §6.2 (table « Test de parité », L983-1003).

Deux niveaux :
- tests de payload (sans base) : le payload construit respecte la table ;
- tests d'intégration (base dev) : le seed appliqué en transaction rejouée
  (rollback à la sortie, la base de dev n'est pas modifiée) respecte la table
  et toutes les traductions correspondent au payload.

Prérequis des tests d'intégration : `docker compose up -d db` puis
`alembic upgrade head`. Sans base joignable, ils sont ignorés (skip).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import get_settings
from app.models.auth import Permission, Role, RolePermission, User, UserRole
from app.models.content import (
    Category,
    ContentNode,
    InterventionType,
    Page,
    PageSection,
    Publication,
    SectionType,
    Sector,
)
from app.models.i18n import EntityTranslation, Language, Redirect
from app.models.partners import Partner
from app.models.site import Office, SiteSetting, TeamMember
from app.seed import build_payload, run_seed
from app.seed.payload import DATA_DIR

CONTENT_DATA = json.loads((DATA_DIR / "content_data.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- payload ----


def test_payload_parity_table() -> None:
    """Table de parité doc 06 L983-1003, lue sur le payload (mode dev)."""
    payload = build_payload(with_demo=True)

    nodes: dict[str, int] = {}
    for node in payload.nodes:
        nodes[node["node_type"]] = nodes.get(node["node_type"], 0) + 1
    assert nodes == {"family": 2, "domain": 10, "group": 20, "service": 94}

    assert len(payload.pages) == 11
    assert sum(1 for page in payload.pages if page["is_in_nav"]) == 8
    assert len(payload.section_types) == 23
    # Chaque type porte sa page d'usage (doc 16 §3.4) ; seuls les types que le
    # site ne rend pas restent hors perimetre d'edition.
    assert all(st["usage"] for st in payload.section_types)
    assert {st["code"] for st in payload.section_types if not st["is_editable"]} == {
        "page_header",
        "coming_soon",
    }
    assert len(payload.sections) == 33
    assert sum(1 for s in payload.sections if s["page_key"] == "home") == 10
    partners_sections = [s for s in payload.sections if s["page_key"] == "partners"]
    assert [s["source_key"] for s in partners_sections] == ["header", "marquee", "grid", "cta"]
    legal = [s for s in payload.sections if s["page_key"] == "legal_notice"]
    assert len(legal) == 3 and all(s["section_type"] == "legal_document" for s in legal)

    assert sum(1 for s in payload.sectors if s["kind"] == "sector") == 3
    assert sum(1 for s in payload.sectors if s["kind"] == "subcategory") == 9
    assert all(s["approved"] is False for s in payload.sectors)
    assert len(payload.categories) == 6
    # 7 publications de démonstration : 6 publiées (pagination) + 1 brouillon.
    assert len(payload.publications) == 7
    assert sum(1 for p in payload.publications if p["status"] == "published") == 6
    assert sum(1 for p in payload.publications if p["status"] == "draft") == 1
    assert all(p["source_key"].startswith("pub-") for p in payload.publications)
    assert len(payload.offices) == 1 and payload.offices[0]["is_headquarters"]
    assert len(payload.team_members) == 1 and payload.team_members[0]["is_founder"]
    assert len(payload.partners) == 8
    assert [p["position"] for p in payload.partners] == list(range(1, 9))
    assert all(p["is_active"] and p["logo_media_id"] is None for p in payload.partners)
    assert all(
        p["translations"][lang]["data"]["description"]
        for p in payload.partners
        for lang in ("fr", "en")
    )
    assert len(payload.redirects) == 4
    assert all(r["status_code"] == 301 for r in payload.redirects)
    assert len(payload.roles) == 6
    assert {r["code"] for r in payload.roles} == {
        "super_admin",
        "admin",
        "editor",
        "reviewer",
        "crm",
        "viewer",
    }
    assert len(payload.languages) == 2

    # Permissions (doc 10 §2 + décisions 2026-11-07) : 95 / 204 (doc 06 §6.2).
    assert len(payload.permissions) == 95
    assert len(payload.role_permissions) == 208
    triples = [(p["module"], p["action"], p["lang"]) for p in payload.permissions]
    assert len(set(triples)) == len(triples), "triplet (module, action, lang) duplique"
    links = [
        (row["role_code"], row["module"], row["action"], row["lang"])
        for row in payload.role_permissions
    ]
    assert len(set(links)) == len(links), "association role/permission dupliquee"

    # Fondateur + comptes de démo (Q-105 / Q-104).
    assert payload.founder["email"] == "fondateur@exauceac.com"
    assert payload.founder["password_hash"] is None
    assert len(payload.demo_users) == 5
    assert {d["role"] for d in payload.demo_users} == {
        "admin",
        "editor",
        "reviewer",
        "crm",
        "viewer",
    }
    assert all(d["password_hash"] is None for d in payload.demo_users)
    assert build_payload(with_demo=False).demo_users == []

    # Pages : legale en draft + banners_pending, 3 systemes (doc 06 L569).
    by_key = {p["page_key"]: p for p in payload.pages}
    legal_page = by_key["legal_notice"]
    assert legal_page["status"] == "draft" and legal_page["banners_pending"]
    assert {key for key, page in by_key.items() if page["is_system"]} == {
        "home",
        "not_found",
        "legal_notice",
    }

    # Positions 1..N par page (parité des blocs).
    positions: dict[str, list[int]] = {}
    for section in payload.sections:
        positions.setdefault(section["page_key"], []).append(section["position"])
    for page_key, pos in positions.items():
        assert pos == list(range(1, len(pos) + 1)), page_key


def _assert_fields_complete(properties: dict[str, Any], path: str) -> None:
    """Chaque champ porte type, titre, widget et cle de site ; listes recursees."""
    for key, schema in properties.items():
        where = f"{path}.{key}"
        assert schema["type"] in {"string", "array"}, where
        assert schema["title"], where
        assert schema["x-widget"] in {"text", "textarea", "list"}, where
        assert schema["x-site-key"], where
        if schema["type"] == "array":
            assert schema["x-widget"] == "list", where
            assert schema["items"]["type"] == "object", where
            assert schema["items"]["properties"], where
            _assert_fields_complete(schema["items"]["properties"], where)
        else:
            assert schema["x-widget"] in {"text", "textarea"}, where
            if "maxLength" in schema:
                assert isinstance(schema["maxLength"], int) and schema["maxLength"] > 0


def test_payload_section_types_schema_complete() -> None:
    """Tout type editable a un schema complet ; deux types seulement sont hors edition."""
    payload = build_payload(with_demo=True)
    types = {st["code"]: st for st in payload.section_types}
    assert len(types) == 23
    assert {code for code, st in types.items() if not st["is_editable"]} == {
        "page_header",
        "coming_soon",
    }

    for code, section_type in types.items():
        # Libelle lisible en francais + code technique, jamais le code seul.
        assert section_type["label"] != code, code
        assert code in section_type["label"], code
        assert section_type["usage"], code

        schema = section_type["translation_schema"]
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert schema["type"] == "object"
        assert schema["title"] == section_type["label"]
        assert schema["additionalProperties"] is True

        if not section_type["is_editable"]:
            assert schema["properties"] == {}, code
            assert schema["required"] == [], code
            continue

        assert schema["properties"], f"{code}: schema vide"
        assert set(schema["required"]) <= set(schema["properties"]), code
        _assert_fields_complete(schema["properties"], code)

    # Valeur calculee par le site : lecture seule au niveau du champ.
    stats_items = types["stats"]["translation_schema"]["properties"]["items"]
    value = stats_items["items"]["properties"]["value"]
    assert value["readOnly"] is True
    assert value["x-site-key"] == "content.data"

    # Champs que le site ne rend pas : absents du schema d'edition.
    hero = types["hero"]["translation_schema"]["properties"]
    assert {"brand_line1", "brand_line2", "subtitle"} == set(hero)
    assert "primary_cta" not in hero and "secondary_cta" not in hero
    assert "empty_text" not in types["publications_grid"]["translation_schema"]["properties"]
    assert "intro" not in types["contact_form"]["translation_schema"]["properties"]
    assert "kicker" not in types["founder_card"]["translation_schema"]["properties"]
    assert "banner_text" not in types["legal_document"]["translation_schema"]["properties"]
    values = types["values_grid"]["translation_schema"]["properties"]
    assert "items" not in values


def test_payload_node_slugs_match_frontend() -> None:
    """Slugs familles/domaines/groupes = frontend ; prestations generees (doc 16 §7)."""
    payload = build_payload(with_demo=True)
    expected: dict[str, dict[str, str]] = {}
    for family in CONTENT_DATA["SERVICES"]:
        expected[family["id"]] = family["slug"]
        for domain in family["domains"]:
            expected[domain["id"]] = domain["slug"]
            for group in domain["groups"]:
                expected[group["id"]] = group["slug"]

    seen_fr: set[str] = set()
    seen_en: set[str] = set()
    for node in payload.nodes:
        slug_fr = node["translations"]["fr"]["slug"]
        slug_en = node["translations"]["en"]["slug"]
        assert slug_fr and slug_en, node["source_key"]
        assert len(slug_fr) <= 120 and len(slug_en) <= 120
        source_key = node["source_key"]
        if source_key in expected:
            # Slugs figes du frontend (famille, domaine, groupe).
            assert node["translations"]["fr"]["slug"] == expected[source_key]["fr"]
            assert node["translations"]["en"]["slug"] == expected[source_key]["en"]
        else:
            # Prestation : source_key = {groupe}/{slug_fr} (doc 13 §2.1).
            assert node["node_type"] == "service"
            assert source_key.startswith(f"{node['parent_source_key']}/")
        if node["node_type"] == "service":
            assert slug_fr not in seen_fr, f"slug FR duplique: {slug_fr}"
            assert slug_en not in seen_en, f"slug EN duplique: {slug_en}"
            seen_fr.add(slug_fr)
            seen_en.add(slug_en)


def test_payload_editorial_coverage() -> None:
    """126 clés editoriales du doc 15 (127 cibles) toutes appliquees au payload."""
    payload = build_payload(with_demo=True)
    assert payload.editorial_keys == 126
    assert payload.editorial_targets == 127  # contact.address -> 2 cibles

    # Les cibles editoriales sont visibles dans les structures du payload.
    home = next(p for p in payload.pages if p["page_key"] == "home")
    assert home["translations"]["fr"]["data"]["nav_label"]
    hero = next(
        s for s in payload.sections if s["page_key"] == "home" and s["source_key"] == "hero"
    )
    assert hero["translations"]["fr"]["data"]["brand_line1"] == "EXAUCE"
    # E2 : banner_text reporte sur les 3 blocs legaux, pas dans site_settings.
    legal_sections = [s for s in payload.sections if s["page_key"] == "legal_notice"]
    for section in legal_sections:
        assert section["translations"]["fr"]["data"]["banner_text"]
    assert all(s["group_key"] != "legal" for s in payload.settings)


# ------------------------------------------------------------------ base ----


@pytest.fixture()
async def session() -> AsyncIterator[AsyncSession]:
    """Session sur la base dev ; skip si PostgreSQL est injoignable."""
    engine = create_async_engine(get_settings().database_url, pool_pre_ping=True)
    try:
        connection = await engine.connect()
    except Exception as exc:  # noqa: BLE001 — types d'erreur réseau variés
        await engine.dispose()
        pytest.skip(
            f"PostgreSQL injoignable ({exc.__class__.__name__}) — "
            "'docker compose up -d db' puis 'alembic upgrade head'"
        )
    sess = AsyncSession(bind=connection)
    try:
        yield sess
    finally:
        await sess.rollback()
        await sess.close()
        await connection.close()
        await engine.dispose()


@pytest.fixture()
async def seeded(session: AsyncSession) -> AsyncSession:
    """Seed applique en transaction (rejouée a la sortie).

    `reconcile_permissions=True` : opt-in explicite pour que la parité voie
    l'état du payload même sur une base dev déjà seedée (liens périmés).
    """
    await run_seed(session, with_demo=True, reconcile_permissions=True)
    return session


async def _count(session: AsyncSession, model: Any, *conditions: Any) -> int:
    stmt = select(func.count()).select_from(model)
    if conditions:
        stmt = stmt.where(*conditions)
    return int((await session.execute(stmt)).scalar_one())


async def test_db_parity_counts(seeded: AsyncSession) -> None:
    """Comptes en base = table de parité doc 06 (mode dev, --with-demo)."""
    by_type = dict(
        (
            await seeded.execute(
                select(ContentNode.node_type, func.count()).group_by(ContentNode.node_type)
            )
        ).all()
    )
    assert by_type == {"family": 2, "domain": 10, "group": 20, "service": 94}

    assert await _count(seeded, Page) == 11
    assert await _count(seeded, Page, Page.is_in_nav.is_(True)) == 8
    assert await _count(seeded, SectionType) == 23
    assert await _count(seeded, SectionType, SectionType.usage != "") == 23
    assert await _count(seeded, SectionType, SectionType.is_editable.is_(True)) == 21
    assert await _count(seeded, SectionType, SectionType.is_editable.is_(False)) == 2
    assert await _count(seeded, PageSection) == 33
    assert (
        await _count(
            seeded,
            PageSection,
            PageSection.page_id.in_(select(Page.id).where(Page.page_key == "home")),
        )
        == 10
    )
    assert await _count(seeded, Sector, Sector.kind == "sector") == 3
    assert await _count(seeded, Sector, Sector.kind == "subcategory") == 9
    assert await _count(seeded, Sector, Sector.approved.is_(True)) == 0
    assert await _count(seeded, Category) == 6
    assert await _count(seeded, Publication) == 7
    assert await _count(seeded, Publication, Publication.status == "published") == 6
    assert await _count(seeded, Publication, Publication.status == "draft") == 1
    assert await _count(seeded, Office) == 1
    assert await _count(seeded, Office, Office.is_headquarters.is_(True)) == 1
    assert await _count(seeded, TeamMember) == 1
    assert await _count(seeded, TeamMember, TeamMember.is_founder.is_(True)) == 1
    assert await _count(seeded, Partner) == 8
    assert await _count(seeded, Partner, Partner.is_active.is_(True)) == 8
    assert await _count(seeded, Redirect) == 4
    assert await _count(seeded, Redirect, Redirect.status_code == 301) == 4
    assert await _count(seeded, Language) == 2
    assert await _count(seeded, Language, Language.is_default.is_(True)) == 1
    # 14 précédents + catégories de partenaires + réglage de démonstration.
    assert await _count(seeded, SiteSetting) == 16
    assert await _count(seeded, SiteSetting, SiteSetting.group_key == "legal") == 0
    recipients = (
        await seeded.execute(
            select(SiteSetting).where(
                SiteSetting.group_key == "contact",
                SiteSetting.setting_key == "lead_alert_recipients",
            )
        )
    ).scalar_one()
    assert recipients.value == {"value": []}

    # Permissions (doc 10 §2 + décisions 2026-11-07) : 95 / 204 (doc 06 §6.2).
    assert await _count(seeded, Permission) == 95
    assert await _count(seeded, RolePermission) == 208
    # Comptes : fondateur + 5 comptes de démo (--with-demo, Q-104/Q-105).
    assert await _count(seeded, User) == 6
    assert await _count(seeded, User, User.password_hash.is_(None)) == 6
    assert await _count(seeded, User, User.email.like("demo-%")) == 5
    assert await _count(seeded, UserRole) == 6
    # Décision Q-105/U1 : auteur des publications = compte fondateur.
    assert await _count(seeded, Publication, Publication.author_id.is_not(None)) == 7

    legal_page = (
        await seeded.execute(select(Page).where(Page.page_key == "legal_notice"))
    ).scalar_one()
    assert legal_page.status == "draft" and legal_page.banners_pending


async def test_db_translations_match_payload(seeded: AsyncSession) -> None:
    """Chaque traduction du payload existe en base, a l'identique (slug/statut/data)."""
    payload = build_payload(with_demo=True)

    def key_map(rows: list[tuple[Any, ...]]) -> dict[Any, uuid.UUID]:
        return dict(rows)

    page_ids = key_map((await seeded.execute(select(Page.page_key, Page.id))).all())
    section_ids = {
        (page_key, source_key): entity_id
        for page_key, source_key, entity_id in (
            await seeded.execute(
                select(Page.page_key, PageSection.source_key, PageSection.id).join(
                    Page, PageSection.page_id == Page.id
                )
            )
        ).all()
    }
    node_ids = key_map((await seeded.execute(select(ContentNode.source_key, ContentNode.id))).all())
    setting_ids = {
        (group_key, setting_key): entity_id
        for group_key, setting_key, entity_id in (
            await seeded.execute(
                select(SiteSetting.group_key, SiteSetting.setting_key, SiteSetting.id)
            )
        ).all()
    }
    simple_ids: dict[str, dict[Any, uuid.UUID]] = {
        "sector": key_map((await seeded.execute(select(Sector.source_key, Sector.id))).all()),
        "interventiontype": key_map(
            (await seeded.execute(select(InterventionType.source_key, InterventionType.id))).all()
        ),
        "category": key_map((await seeded.execute(select(Category.source_key, Category.id))).all()),
        "office": key_map((await seeded.execute(select(Office.source_key, Office.id))).all()),
        "team_member": key_map(
            (await seeded.execute(select(TeamMember.source_key, TeamMember.id))).all()
        ),
        "partner": key_map((await seeded.execute(select(Partner.source_key, Partner.id))).all()),
        "publication": key_map(
            (await seeded.execute(select(Publication.source_key, Publication.id))).all()
        ),
    }

    expected: dict[tuple[str, uuid.UUID, str], dict[str, Any]] = {}

    def add(entity_type: str, entity_id: uuid.UUID, translations: dict[str, Any]) -> None:
        for lang, spec in translations.items():
            expected[(entity_type, entity_id, lang)] = spec

    for page in payload.pages:
        add("page", page_ids[page["page_key"]], page["translations"])
    for section in payload.sections:
        add(
            "page_section",
            section_ids[(section["page_key"], section["source_key"])],
            section["translations"],
        )
    for node in payload.nodes:
        add("node", node_ids[node["source_key"]], node["translations"])
    for setting in payload.settings:
        add(
            "setting",
            setting_ids[(setting["group_key"], setting["setting_key"])],
            setting["translations"],
        )
    for entity_type, entities in (
        ("sector", payload.sectors),
        ("interventiontype", payload.intervention_types),
        ("category", payload.categories),
        ("office", payload.offices),
        ("team_member", payload.team_members),
        ("partner", payload.partners),
        ("publication", payload.publications),
    ):
        for entity in entities:
            add(entity_type, simple_ids[entity_type][entity["source_key"]], entity["translations"])

    rows = (await seeded.execute(select(EntityTranslation))).scalars().all()
    live = {(row.entity_type, row.entity_id, row.lang): row for row in rows}
    assert set(live) == set(expected), "ecart de cles de traduction"
    for key, spec in expected.items():
        row = live[key]
        assert row.slug == spec["slug"], key
        assert row.status == spec["status"], key
        assert row.data == spec["data"], key

    # Valeurs non traduites des settings (doc 16 §9).
    for setting in payload.settings:
        row = (
            await seeded.execute(
                select(SiteSetting).where(
                    SiteSetting.group_key == setting["group_key"],
                    SiteSetting.setting_key == setting["setting_key"],
                )
            )
        ).scalar_one()
        assert row.value == setting["value"]
        assert row.is_translatable == setting["is_translatable"]


async def test_db_section_list_fields_are_lists(seeded: AsyncSession) -> None:
    """Tout champ de section declare `array` est stocke en liste d'objets.

    Le seed stockait `items` comme objet indexe par cle (`items.onecca.text`) :
    l'editeur affichait « 0/1 ». Ce garde-fou echoue si un champ a liste
    revient au format objet, en brouillon comme en version publiee.
    """
    schemas = {
        section_type.code: section_type.translation_schema.get("properties", {})
        for section_type in (await seeded.execute(select(SectionType))).scalars()
    }
    rows = (
        await seeded.execute(
            select(
                PageSection.section_type,
                EntityTranslation.data,
                EntityTranslation.published_data,
            )
            .join(
                EntityTranslation,
                EntityTranslation.entity_id == PageSection.id,
            )
            .where(EntityTranslation.entity_type == "page_section")
        )
    ).all()
    assert rows

    checked = 0
    for section_type, data, published in rows:
        list_keys = [
            key for key, prop in schemas[section_type].items() if prop.get("type") == "array"
        ]
        for payload in (data, published):
            if not payload:
                continue
            for key in list_keys:
                if key not in payload:
                    continue
                value = payload[key]
                assert isinstance(value, list), (
                    f"{section_type}.{key} stocke en {type(value).__name__} au lieu d'une liste"
                )
                # Les listes issues de cles symboliques (`items[onecca]`,
                # `rows[focus]`) portent l'identifiant stable dans `key`.
                if section_type in {"trust_bar", "stats", "interventions_compare"}:
                    assert all(isinstance(item, dict) and "key" in item for item in value), (
                        f"{section_type}.{key} : element sans champ 'key'"
                    )
                checked += 1

    assert checked > 0, "aucun champ a liste verifie : seed ou schema inattendu"


async def test_db_founder_and_roles(seeded: AsyncSession) -> None:
    """Compte fondateur sans mot de passe + roles semes (doc 06 §6.2, Q-105)."""
    assert await _count(seeded, Role) == 6
    users = (await seeded.execute(select(User))).scalars().all()
    assert len(users) == 6  # fondateur + 5 comptes de démo (--with-demo)
    founder = next(u for u in users if u.email == "fondateur@exauceac.com")
    assert founder.password_hash is None
    assert founder.must_reset_password is True
    assert founder.default_lang == "fr"

    # Les publications sont attribuées au fondateur (décision Q-105/U1).
    pubs = (await seeded.execute(select(Publication))).scalars().all()
    assert all(pub.author_id == founder.id for pub in pubs)

    # Auteur des liens : 6 (fondateur + 5 démo), rôle du fondateur = super_admin.
    links = (await seeded.execute(select(UserRole))).scalars().all()
    assert len(links) == 6
    founder_role_id = next(link.role_id for link in links if link.user_id == founder.id)
    role = (await seeded.execute(select(Role).where(Role.id == founder_role_id))).scalar_one()
    assert role.code == "super_admin"


async def test_db_permission_matrix(seeded: AsyncSession) -> None:
    """Distribution des permissions par rôle = décisions 2026-11-03 (doc 10 §2)."""
    payload = build_payload(with_demo=True)

    role_ids = {r.code: r.id for r in (await seeded.execute(select(Role))).scalars()}
    perm_ids = {
        (p.module, p.action, p.lang): p.id
        for p in (await seeded.execute(select(Permission))).scalars()
    }
    expected: dict[str, set[uuid.UUID]] = {}
    for link in payload.role_permissions:
        expected.setdefault(link["role_code"], set()).add(
            perm_ids[(link["module"], link["action"], link["lang"])]
        )

    rows = (await seeded.execute(select(RolePermission))).scalars().all()
    live: dict[uuid.UUID, set[uuid.UUID]] = {}
    for row in rows:
        live.setdefault(row.role_id, set()).add(row.permission_id)

    # viewer (« Lecteur ») n'a aucune ligne : absent de la jonction par construction.
    assert set(live) == set(role_ids.values()) - {role_ids["viewer"]}
    for code, perms in expected.items():
        assert live.get(role_ids[code], set()) == perms, code

    # Rôles à privilège et rôle Lecteur (aucune permission).
    assert len(expected["super_admin"]) == 95  # toutes les permissions
    assert (
        len(expected["admin"]) == 69
    )  # ses 11 modules (9 + media + leads) + review pages/publications
    assert len(expected["editor"]) == 25  # pages/tree/publications/media (sans delete média)
    assert len(expected["crm"]) == 11  # leads + clients
    assert expected.get("viewer", set()) == set()  # « Lecteur » : aucune permission
