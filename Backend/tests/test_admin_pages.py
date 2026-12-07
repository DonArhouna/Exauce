"""Tests des routes d'édition des pages — contrat `/admin/pages` (EF-501).

Couvre : 401/403, liste triée (`title`, `section_count`), détail et 404,
verrou optimiste (`409 CONFLICT`), écriture du contenu et du SEO par langue,
`403 NOT_PERMITTED_LANG`, sections (type inconnu, type non éditable,
réordonnancement, validation `errors[].field`, `readOnly` ignoré, suppression),
workflow en quatre routes (auto-approbation interdite, rejet motivé,
`banners_pending`) et journal d'audit.

Chaque test travaille sur une page jetable créée par `temp_page` : les pages
du seed ne sont jamais modifiées.
"""

from __future__ import annotations

import uuid
from typing import Any

from conftest import API_PREFIX, auth_password_hash, login_admin
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import (
    Permission,
    Role,
    RolePermission,
    User,
    UserRole,
)
from app.models.content import Page
from app.models.i18n import EntityTranslation
from app.models.leads import AuditLog

PAGES = f"{API_PREFIX}/admin/pages"
EDITOR = "auth-editor@exauceac.com"
#: `admin` porte `pages:publish` + `pages:review` (pas de vue/édition).
ADMIN = "auth-manager@exauceac.com"
ROOT = "auth-root@exauceac.com"


def _csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def _sections(body: dict[str, Any]) -> list[dict[str, Any]]:
    return body.get("sections", body.get("page", {}).get("sections", []))


# --------------------------------------------------------------------- 401 ---


def test_pages_require_session(client: TestClient) -> None:
    page_id = uuid.uuid4()
    for path in (PAGES, f"{PAGES}/{page_id}"):
        response = client.get(path)
        assert response.status_code == 401, (path, response.text)
        assert response.json()["code"] == "UNAUTHENTICATED"


# --------------------------------------------------------------------- 403 ---


def test_pages_require_permission(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    response = client.get(PAGES)
    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


def test_editor_cannot_publish(client: TestClient, temp_page) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)
    response = client.post(
        f"{PAGES}/{temp_page['id']}/publish",
        json={"revision": 0},
        headers=_csrf(client),
    )
    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


# ------------------------------------------------------------------ lecture ---


def test_pages_list(client: TestClient, temp_page) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)
    response = client.get(PAGES)
    assert response.status_code == 200
    items = response.json()
    assert isinstance(items, list)
    assert all(
        {"id", "page_key", "title", "section_count", "status"} <= set(item) for item in items
    )

    ordered = [
        (not item["is_in_nav"], item["nav_position"] or 0, item["page_key"]) for item in items
    ]
    assert ordered == sorted(ordered)

    temp = next(item for item in items if item["page_key"] == temp_page["key"])
    assert temp["title"] == {"fr": "Titre fr", "en": "Titre en"}
    assert temp["section_count"] == 2
    assert temp["status"] == "draft"


def test_page_detail_and_404(client: TestClient, temp_page) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)
    response = client.get(f"{PAGES}/{temp_page['id']}")
    assert response.status_code == 200
    body = response.json()
    assert body["revision"] == 0
    assert body["page_key"] == temp_page["key"]
    assert [section["position"] for section in body["sections"]] == [1, 2]
    assert body["sections"][0]["data"]["fr"]["title"] == "Section hero fr"
    assert set(body["titles"]) == {"fr", "en"}

    missing = client.get(f"{PAGES}/{uuid.uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["code"] == "CONTENT_NOT_FOUND"


def test_stale_revision_conflict(client: TestClient, temp_page) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)
    put = client.put(
        f"{PAGES}/{temp_page['id']}/content/fr",
        json={"revision": 99, "title": "Périmé"},
        headers=_csrf(client),
    )
    assert put.status_code == 409
    assert put.json()["code"] == "CONFLICT"

    patch = client.patch(
        f"{PAGES}/{temp_page['id']}",
        json={"revision": 99, "is_in_nav": True},
        headers=_csrf(client),
    )
    assert patch.status_code == 409
    assert patch.json()["code"] == "CONFLICT"


# ----------------------------------------------------------------- écriture ---


async def test_put_page_content_by_lang(client: TestClient, temp_page) -> None:  # noqa: ANN001
    session: AsyncSession = temp_page["session"]
    login_admin(client, EDITOR)
    response = client.put(
        f"{PAGES}/{temp_page['id']}/content/fr",
        json={"revision": 0, "title": "Nouveau titre", "intro": "Nouvelle intro"},
        headers=_csrf(client),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["revision"] == 1
    assert body["titles"] == {"fr": "Nouveau titre", "en": "Titre en"}
    assert body["intro"] == {"fr": "Nouvelle intro", "en": "Intro en"}

    translation = (
        await session.execute(
            select(EntityTranslation).where(
                EntityTranslation.entity_type == "page",
                EntityTranslation.entity_id == temp_page["id"],
                EntityTranslation.lang == "fr",
            )
        )
    ).scalar_one()
    await session.refresh(translation)
    assert translation.status == "draft"

    # Une écriture sans aucun champ est refusée (aucune révision consommée).
    empty = client.put(
        f"{PAGES}/{temp_page['id']}/content/fr",
        json={"revision": 1},
        headers=_csrf(client),
    )
    assert empty.status_code == 422
    assert empty.json()["code"] == "VALIDATION_ERROR"


def test_put_page_seo_requires_seo_permission(
    client: TestClient,
    temp_page,  # noqa: ANN001
) -> None:
    login_admin(client, EDITOR)
    forbidden = client.put(
        f"{PAGES}/{temp_page['id']}/seo/fr",
        json={"revision": 0, "seo_title": "SEO"},
        headers=_csrf(client),
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "FORBIDDEN"

    login_admin(client, ROOT)
    response = client.put(
        f"{PAGES}/{temp_page['id']}/seo/en",
        json={"revision": 0, "seo_title": "SEO EN", "seo_description": "Desc EN"},
        headers=_csrf(client),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["seo_title"] == {"fr": "SEO fr", "en": "SEO EN"}
    assert body["seo_description"] == {"fr": "Description fr", "en": "Desc EN"}


async def _fr_only_account(session: AsyncSession, email: str) -> dict[str, Any]:
    """Rôle temporaire `pages:edit` limité au français + compte de test."""
    role = Role(code=f"fr_only_{uuid.uuid4().hex[:8]}", label="Test FR seulement")
    session.add(role)
    await session.flush()

    permission = (
        await session.execute(
            select(Permission).where(
                Permission.module == "pages",
                Permission.action == "edit",
                Permission.lang == "fr",
            )
        )
    ).scalar_one_or_none()
    created_permission = permission is None
    if permission is None:
        permission = Permission(module="pages", action="edit", lang="fr")
        session.add(permission)
        await session.flush()

    session.add(RolePermission(role_id=role.id, permission_id=permission.id))
    user = User(
        email=email,
        display_name="Compte FR seulement",
        password_hash=auth_password_hash(),
        is_active=True,
        default_lang="fr",
    )
    session.add(user)
    await session.flush()
    session.add(UserRole(user_id=user.id, role_id=role.id))
    await session.commit()
    return {
        "email": email,
        "user_id": user.id,
        "role_id": role.id,
        "permission_id": permission.id,
        "created_permission": created_permission,
    }


async def _drop_fr_only_account(session: AsyncSession, account: dict[str, Any]) -> None:
    # Le compte `auth-*` est purgé par la fixture `auth_env` (avec ses entrées
    # d'audit) : le supprimer ici violerait la FK `audit_log.actor_id`.
    await session.execute(delete(Role).where(Role.id == account["role_id"]))
    if account["created_permission"]:
        await session.execute(delete(Permission).where(Permission.id == account["permission_id"]))
    await session.commit()


async def test_page_content_language_permission(
    client: TestClient,
    temp_page,
    auth_env,  # noqa: ANN001
) -> None:
    session: AsyncSession = auth_env["session"]
    account = await _fr_only_account(session, "auth-fr-only@exauceac.com")
    try:
        login_admin(client, account["email"])
        forbidden = client.put(
            f"{PAGES}/{temp_page['id']}/content/en",
            json={"revision": 0, "title": "English"},
            headers=_csrf(client),
        )
        assert forbidden.status_code == 403
        assert forbidden.json()["code"] == "NOT_PERMITTED_LANG"

        allowed = client.put(
            f"{PAGES}/{temp_page['id']}/content/fr",
            json={"revision": 0, "title": "Français"},
            headers=_csrf(client),
        )
        assert allowed.status_code == 200
        assert allowed.json()["titles"]["fr"] == "Français"
    finally:
        await _drop_fr_only_account(session, account)


# ----------------------------------------------------------------- sections ---


def test_section_create_move_delete(client: TestClient, temp_page) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)
    created = client.post(
        f"{PAGES}/{temp_page['id']}/sections",
        json={
            "section_type": "cta",
            "position": 3,
            "revision": 0,
            "data": {"fr": {"title": "Nouveau CTA"}, "en": {"title": "New CTA"}},
        },
        headers=_csrf(client),
    )
    assert created.status_code == 201, created.text
    body = created.json()
    section_id = body["section"]["id"]
    assert body["page"]["revision"] == 1
    assert [section["position"] for section in _sections(body)] == [1, 2, 3]

    moved = client.patch(
        f"{API_PREFIX}/admin/sections/{section_id}",
        json={"revision": 1, "position": 1},
        headers=_csrf(client),
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["page"]["revision"] == 2
    assert [section["section_type"] for section in _sections(moved.json())] == [
        "cta",
        "hero",
        "cta",
    ]

    deleted = client.delete(
        f"{API_PREFIX}/admin/sections/{section_id}",
        params={"revision": 2},
        headers=_csrf(client),
    )
    assert deleted.status_code == 204, deleted.text

    detail = client.get(f"{PAGES}/{temp_page['id']}")
    assert detail.status_code == 200
    remaining = detail.json()
    assert remaining["revision"] == 3
    assert remaining["section_count"] == 2
    assert [section["position"] for section in remaining["sections"]] == [1, 2]


def test_section_validation_and_editable(client: TestClient, temp_page) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)

    unknown = client.post(
        f"{PAGES}/{temp_page['id']}/sections",
        json={"section_type": "inconnu", "position": 3, "revision": 0},
        headers=_csrf(client),
    )
    assert unknown.status_code == 422
    assert unknown.json()["code"] == "VALIDATION_ERROR"

    not_editable = client.post(
        f"{PAGES}/{temp_page['id']}/sections",
        json={"section_type": "page_header", "position": 3, "revision": 0},
        headers=_csrf(client),
    )
    assert not_editable.status_code == 409
    assert not_editable.json()["code"] == "SECTION_TYPE_NOT_EDITABLE"

    stats = client.post(
        f"{PAGES}/{temp_page['id']}/sections",
        json={"section_type": "stats", "position": 3, "revision": 0},
        headers=_csrf(client),
    )
    assert stats.status_code == 201, stats.text
    stats_id = stats.json()["section"]["id"]

    # `value` est `readOnly` : fourni, il est ignoré ; absent, il n'est pas requis.
    written = client.put(
        f"{API_PREFIX}/admin/sections/{stats_id}/content/fr",
        json={"revision": 1, "data": {"items": [{"label": "Clients", "value": "999"}]}},
        headers=_csrf(client),
    )
    assert written.status_code == 200, written.text
    stored = written.json()["section"]["data"]["fr"]
    assert stored["items"] == [{"label": "Clients"}]

    cta_id = temp_page["section_ids"][1]
    missing = client.put(
        f"{API_PREFIX}/admin/sections/{cta_id}/content/fr",
        json={"revision": 2, "data": {"title": ""}},
        headers=_csrf(client),
    )
    assert missing.status_code == 422
    assert missing.json()["errors"][0]["field"] == "title"
    assert missing.json()["errors"][0]["code"] == "REQUIRED"

    too_long = client.put(
        f"{API_PREFIX}/admin/sections/{cta_id}/content/fr",
        json={"revision": 2, "data": {"title": "x" * 81}},
        headers=_csrf(client),
    )
    assert too_long.status_code == 422
    assert too_long.json()["errors"][0]["field"] == "title"
    assert too_long.json()["errors"][0]["code"] == "MAX_LENGTH"

    # Liste d'objets : le chemin pointe l'élément fautif.
    nested = client.put(
        f"{API_PREFIX}/admin/sections/{stats_id}/content/en",
        json={"revision": 2, "data": {"items": [{"label": "x" * 41}]}},
        headers=_csrf(client),
    )
    assert nested.status_code == 422
    assert nested.json()["errors"][0]["field"] == "items.0.label"

    valid = client.put(
        f"{API_PREFIX}/admin/sections/{cta_id}/content/fr",
        json={"revision": 2, "data": {"title": "Parlons de votre projet"}},
        headers=_csrf(client),
    )
    assert valid.status_code == 200
    assert valid.json()["section"]["data"]["fr"]["title"] == "Parlons de votre projet"


# ----------------------------------------------------------------- workflow ---


async def test_workflow_publish(client: TestClient, temp_page, auth_env) -> None:  # noqa: ANN001
    session: AsyncSession = auth_env["session"]
    login_admin(client, EDITOR)
    submitted = client.post(
        f"{PAGES}/{temp_page['id']}/submit-review",
        json={"revision": 0},
        headers=_csrf(client),
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["status"] == "in_review"
    assert submitted.json()["revision"] == 1

    # Le rédacteur n'a pas `pages:review`.
    denied = client.post(
        f"{PAGES}/{temp_page['id']}/approve",
        json={"revision": 1},
        headers=_csrf(client),
    )
    assert denied.status_code == 403

    login_admin(client, ROOT)
    approved = client.post(
        f"{PAGES}/{temp_page['id']}/approve",
        json={"revision": 1},
        headers=_csrf(client),
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"
    assert approved.json()["revision"] == 2

    published = client.post(
        f"{PAGES}/{temp_page['id']}/publish",
        json={"revision": 2},
        headers=_csrf(client),
    )
    assert published.status_code == 200, published.text
    assert published.json()["status"] == "published"
    assert published.json()["revision"] == 3

    statuses = list(
        (
            await session.execute(
                select(
                    EntityTranslation.status,
                    EntityTranslation.published_at,
                    EntityTranslation.published_data,
                ).where(
                    EntityTranslation.entity_id.in_([temp_page["id"], *temp_page["section_ids"]])
                )
            )
        ).all()
    )
    assert statuses
    assert all(status == "published" for status, _, _ in statuses)
    assert all(published_at is not None for _, published_at, _ in statuses)
    assert all(published_data is not None for _, _, published_data in statuses)

    rows = list(
        (
            await session.execute(
                select(AuditLog.action).where(AuditLog.entity_id == temp_page["id"])
            )
        ).scalars()
    )
    assert {"page.workflow", "page.publish"} <= set(rows)


async def test_workflow_auto_approval_and_reject(
    client: TestClient,
    temp_page,
    auth_env,  # noqa: ANN001
) -> None:
    session: AsyncSession = auth_env["session"]
    login_admin(client, ROOT)
    submitted = client.post(
        f"{PAGES}/{temp_page['id']}/submit-review",
        json={"revision": 0},
        headers=_csrf(client),
    )
    assert submitted.status_code == 200

    self_approval = client.post(
        f"{PAGES}/{temp_page['id']}/approve",
        json={"revision": 1},
        headers=_csrf(client),
    )
    assert self_approval.status_code == 403
    assert self_approval.json()["code"] == "AUTO_APPROVAL_FORBIDDEN"

    no_reason = client.post(
        f"{PAGES}/{temp_page['id']}/reject",
        json={"revision": 1},
        headers=_csrf(client),
    )
    assert no_reason.status_code == 422
    assert no_reason.json()["errors"][0]["field"] == "comment"

    rejected = client.post(
        f"{PAGES}/{temp_page['id']}/reject",
        json={"revision": 1, "comment": "À retravailler"},
        headers=_csrf(client),
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "draft"
    assert rejected.json()["revision"] == 2

    page = await session.execute(
        select(EntityTranslation.status).where(
            EntityTranslation.entity_type == "page",
            EntityTranslation.entity_id == temp_page["id"],
        )
    )
    assert set(page.scalars()) == {"published"}


def test_workflow_banners_pending_blocks_publish(
    client: TestClient,
    temp_page,  # noqa: ANN001
) -> None:
    login_admin(client, EDITOR)
    patched = client.patch(
        f"{PAGES}/{temp_page['id']}",
        json={"revision": 0, "banners_pending": True},
        headers=_csrf(client),
    )
    assert patched.status_code == 200
    assert patched.json()["revision"] == 1

    assert (
        client.post(
            f"{PAGES}/{temp_page['id']}/submit-review",
            json={"revision": 1},
            headers=_csrf(client),
        ).status_code
        == 200
    )

    login_admin(client, ROOT)
    assert (
        client.post(
            f"{PAGES}/{temp_page['id']}/approve",
            json={"revision": 2},
            headers=_csrf(client),
        ).status_code
        == 200
    )
    blocked = client.post(
        f"{PAGES}/{temp_page['id']}/publish",
        json={"revision": 3},
        headers=_csrf(client),
    )
    assert blocked.status_code == 422
    assert blocked.json()["code"] == "VALIDATION_ERROR"
    assert blocked.json()["errors"][0]["field"] == "banners_pending"


# ------------------------------------------------------- bout en bout public ---


async def test_edit_publish_then_visible_on_public_page(
    client: TestClient,
    temp_page,  # noqa: ANN001
) -> None:
    """Modifier un champ, publier, le retrouver sur `GET /pages/{key}`.

    Parcours réel sans raccourci en base : écriture d'une section en FR
    (`draft`), soumission, approbation par un autre compte, publication, puis
    lecture de la route publique consommée par le site.
    """
    section_id = temp_page["section_ids"][1]  # bloc `cta` (position 2)
    login_admin(client, EDITOR)
    written = client.put(
        f"{API_PREFIX}/admin/sections/{section_id}/content/fr",
        json={"revision": 0, "data": {"title": "Parlons de votre projet"}},
        headers=_csrf(client),
    )
    assert written.status_code == 200, written.text
    assert written.json()["page"]["revision"] == 1
    assert written.json()["section"]["data"]["fr"]["title"] == "Parlons de votre projet"

    assert (
        client.post(
            f"{PAGES}/{temp_page['id']}/submit-review",
            json={"revision": 1},
            headers=_csrf(client),
        ).status_code
        == 200
    )

    login_admin(client, ROOT)
    assert (
        client.post(
            f"{PAGES}/{temp_page['id']}/approve",
            json={"revision": 2},
            headers=_csrf(client),
        ).status_code
        == 200
    )
    published = client.post(
        f"{PAGES}/{temp_page['id']}/publish",
        json={"revision": 3},
        headers=_csrf(client),
    )
    assert published.status_code == 200, published.text
    assert published.json()["status"] == "published"
    assert published.json()["revision"] == 4

    public = client.get(f"{API_PREFIX}/pages/{temp_page['key']}", params={"lang": "fr"})
    assert public.status_code == 200, public.text
    body = public.json()
    assert body["status"] == "published"
    assert body["revision"] == 4
    section = next(item for item in body["sections"] if item["id"] == str(section_id))
    assert section["data"]["fr"]["title"] == "Parlons de votre projet"


async def test_editing_a_published_page_reopens_the_workflow(
    client: TestClient,
    temp_page,  # noqa: ANN001
) -> None:
    """Une page **publiée** repasse en brouillon dès qu'on la modifie.

    Sans cette réouverture, aucune transition ne part de `published` : le
    contenu modifié d'une page en ligne ne pouvait plus être republié (constat
    du 2026-11-28). Le parcours complet est rejoué jusqu'à la lecture publique.
    """
    session: AsyncSession = temp_page["session"]
    await session.execute(update(Page).where(Page.id == temp_page["id"]).values(status="published"))
    await session.commit()

    section_id = temp_page["section_ids"][1]
    login_admin(client, EDITOR)
    written = client.put(
        f"{API_PREFIX}/admin/sections/{section_id}/content/fr",
        json={"revision": 0, "data": {"title": "Parlons de votre projet"}},
        headers=_csrf(client),
    )
    assert written.status_code == 200, written.text
    assert written.json()["page"]["status"] == "draft"

    submitted = client.post(
        f"{PAGES}/{temp_page['id']}/submit-review",
        json={"revision": 1},
        headers=_csrf(client),
    )
    assert submitted.status_code == 200, submitted.text

    # Approbation et publication par un autre compte (RBAC + anti-auto-validation).
    login_admin(client, ROOT)
    for path, revision in (("approve", 2), ("publish", 3)):
        response = client.post(
            f"{PAGES}/{temp_page['id']}/{path}",
            json={"revision": revision},
            headers=_csrf(client),
        )
        assert response.status_code == 200, (path, response.text)

    public = client.get(f"{API_PREFIX}/pages/{temp_page['key']}", params={"lang": "fr"})
    assert public.status_code == 200, public.text
    body = public.json()
    assert body["status"] == "published"
    section = next(item for item in body["sections"] if item["id"] == str(section_id))
    assert section["data"]["fr"]["title"] == "Parlons de votre projet"


async def test_public_serves_last_published_until_republish(
    client: TestClient,
    temp_page,  # noqa: ANN001
) -> None:
    """Publier, éditer, relire : l'ancienne version reste ; republier : la nouvelle.

    Le public lit `published_data`, figé à la publication. L'édition écrit le
    brouillon `data` et repasse la page en `draft` : le site continue de servir
    la dernière version en ligne jusqu'à la republication.
    """
    section_id = temp_page["section_ids"][1]
    login_admin(client, EDITOR)

    def write(title: str, revision: int) -> Any:
        response = client.put(
            f"{API_PREFIX}/admin/sections/{section_id}/content/fr",
            json={"revision": revision, "data": {"title": title}},
            headers=_csrf(client),
        )
        assert response.status_code == 200, response.text
        return response.json()

    def public_title() -> str:
        body = client.get(f"{API_PREFIX}/pages/{temp_page['key']}", params={"lang": "fr"}).json()
        section = next(item for item in body["sections"] if item["id"] == str(section_id))
        return str(section["data"]["fr"]["title"])

    def publish(revision: int) -> None:
        assert (
            client.post(
                f"{PAGES}/{temp_page['id']}/submit-review",
                json={"revision": revision},
                headers=_csrf(client),
            ).status_code
            == 200
        )
        login_admin(client, ROOT)
        assert (
            client.post(
                f"{PAGES}/{temp_page['id']}/approve",
                json={"revision": revision + 1},
                headers=_csrf(client),
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"{PAGES}/{temp_page['id']}/publish",
                json={"revision": revision + 2},
                headers=_csrf(client),
            ).status_code
            == 200
        )

    # 1. Édition en brouillon : le public garde la version publiée.
    written = write("Version brouillon", 0)
    assert written["page"]["revision"] == 1
    assert public_title() == "Section cta fr"

    # 2. Republication : la nouvelle version apparaît.
    publish(1)
    assert public_title() == "Version brouillon"

    # 3. Deuxième cycle : édition puis republication.
    login_admin(client, EDITOR)
    written = write("Deuxième version", 4)
    assert written["page"]["revision"] == 5
    assert public_title() == "Version brouillon"
    publish(5)
    assert public_title() == "Deuxième version"


# ---------------------------------------------------------------- admin review ---


async def test_admin_approves_editor_page(client: TestClient, temp_page, auth_env) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)
    submitted = client.post(
        f"{PAGES}/{temp_page['id']}/submit-review",
        json={"revision": 0},
        headers=_csrf(client),
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["status"] == "in_review"

    login_admin(client, ADMIN)
    approved = client.post(
        f"{PAGES}/{temp_page['id']}/approve",
        json={"revision": 1},
        headers=_csrf(client),
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"


async def test_admin_cannot_approve_own_page(client: TestClient, temp_page, auth_env) -> None:  # noqa: ANN001
    session = auth_env["session"]
    admin_id = auth_env["users"][ADMIN]
    page = await session.get(Page, temp_page["id"])
    page.status = "in_review"
    page.submitted_by = admin_id
    page.revision = 1
    await session.commit()

    login_admin(client, ADMIN)
    self_approval = client.post(
        f"{PAGES}/{temp_page['id']}/approve",
        json={"revision": 1},
        headers=_csrf(client),
    )
    assert self_approval.status_code == 403
    assert self_approval.json()["code"] == "AUTO_APPROVAL_FORBIDDEN"
