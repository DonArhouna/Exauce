"""Administration de l'arbre des services — aller-retour contre l'API réelle.

Couvre : lecture complète, création, renommage avec ancre et redirections
301 (famille → ses domaines, domaine déplacé), publication/désactivation,
versions et restauration, `source_key` figée, règles de suppression (enfants,
cascade réservée à l'administrateur, dernier nœud publié, suppression logique
restaurable par `POST /admin/tree/{id}/restore`, ancienne URL répondante en FR
et EN) et refus d'ancre pour un éditeur.

Les tests sont synchrones (`TestClient`) : les vérifications qui portent sur
la table `redirects` ou sur l'état du seed ouvrent leur propre connexion dans
un `asyncio.run`, refermée aussitôt.

Les nœuds créés portent `source_key = admin-…` ; la fixture `clean_tree` les
efface et réactive les nœuds du seed qu'un test aurait archivés, avant et
après chaque test : la base de développement reste au seed.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from conftest import API_PREFIX, login_admin
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings

TREE = f"{API_PREFIX}/admin/content/tree"
PUBLIC_TREE = f"{API_PREFIX}/services-tree"
#: `auth-root` (super_admin) est pré-enrôlé TOTP ; `auth-admin` exigerait un
#: enrôlement MFA que `login_admin` ne joue pas.
ADMIN = "auth-root@exauceac.com"
EDITOR = "auth-editor@exauceac.com"
#: Préfixe des `source_key` créés par les tests.
TEST_PREFIX = "admin-"


def _csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def _title() -> str:
    return f"Noeud test {uuid.uuid4().hex[:8]}"


def _flatten(families: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Indexe les nœuds d'un arbre public par type."""
    result: dict[str, list[dict[str, Any]]] = {"family": [], "domain": [], "group": []}
    for family in families:
        result["family"].append(family)
        for domain in family.get("domains", []):
            result["domain"].append(domain)
            for group in domain.get("groups", []):
                result["group"].append(group)
                for service in group.get("services", []):
                    result.setdefault("service", []).append(service)
    return result


def _ids(families: list[dict[str, Any]]) -> set[str]:
    return {node["id"] for nodes in _flatten(families).values() for node in nodes}


def _create(
    client: TestClient,
    node_type: str,
    parent_id: str | None,
    title: str,
) -> dict[str, Any]:
    response = client.post(
        TREE,
        json={
            "node_type": node_type,
            "parent_id": parent_id,
            "translations": {"fr": {"title": title}, "en": {"title": f"{title} EN"}},
        },
        headers=_csrf(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _publish(client: TestClient, node_id: str) -> dict[str, Any]:
    response = client.patch(
        f"{API_PREFIX}/admin/tree/{node_id}", json={"is_active": True}, headers=_csrf(client)
    )
    assert response.status_code == 200, response.text
    return response.json()


def _restore(client: TestClient, node_id: str) -> dict[str, Any]:
    response = client.post(f"{API_PREFIX}/admin/tree/{node_id}/restore", headers=_csrf(client))
    assert response.status_code == 200, response.text
    return response.json()


def _status(client: TestClient, path: str, lang: str) -> int:
    """Code HTTP d'une URL publique (`/familles/{slug}`, `/domains/{slug}`)."""
    return client.get(f"{API_PREFIX}{path}", params={"lang": lang}).status_code


def _redirects(*node_ids: str) -> dict[str, tuple[str, int]]:
    """`old_path -> (target_path, status_code)` pour ces nœuds, lu en base.

    Connexion dédiée et fermée dans l'appel : le `TestClient` tient sa propre
    boucle, et les écritures de l'API sont commitées avant la lecture. Les
    redirections d'une famille renommée portent l'`entity_id` de chaque
    domaine concerné, d'où la liste d'identifiants.
    """

    async def _load() -> dict[str, tuple[str, int]]:
        engine = create_async_engine(get_settings().database_url)
        try:
            async with engine.connect() as connection:
                rows = (
                    await connection.execute(
                        text(
                            "SELECT old_path, target_path, status_code FROM redirects "
                            "WHERE entity_type = 'node' AND entity_id = ANY(:ids)"
                        ),
                        {"ids": [uuid.UUID(node_id) for node_id in node_ids]},
                    )
                ).all()
        finally:
            await engine.dispose()
        return {old: (target, int(code)) for old, target, code in rows}

    return asyncio.run(_load())


def _set_seed_families(status: str) -> None:
    """Archive/réactive les familles du seed (les nœuds `admin-*` sont exclus)."""

    async def _apply() -> None:
        engine = create_async_engine(get_settings().database_url)
        try:
            async with engine.begin() as connection:
                await connection.execute(
                    text(
                        "UPDATE content_nodes SET status = :status "
                        "WHERE node_type = 'family' "
                        "AND (source_key IS NULL OR source_key NOT LIKE 'admin-%')"
                    ),
                    {"status": status},
                )
        finally:
            await engine.dispose()

    asyncio.run(_apply())


async def _reset_tree() -> None:
    """Efface les nœuds `admin-*` et réactive les nœuds du seed archivés."""
    engine = create_async_engine(get_settings().database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "UPDATE content_nodes SET status = 'published' "
                    "WHERE status = 'archived' "
                    "AND (source_key IS NULL OR source_key NOT LIKE 'admin-%')"
                )
            )
            await connection.execute(
                text(
                    "DELETE FROM content_versions WHERE entity_type = 'node' AND entity_id IN "
                    "(SELECT id FROM content_nodes WHERE source_key LIKE 'admin-%')"
                )
            )
            await connection.execute(
                text(
                    "DELETE FROM entity_translations WHERE entity_type = 'node' AND entity_id IN "
                    "(SELECT id FROM content_nodes WHERE source_key LIKE 'admin-%')"
                )
            )
            await connection.execute(
                text(
                    "DELETE FROM redirects WHERE entity_type = 'node' AND entity_id IN "
                    "(SELECT id FROM content_nodes WHERE source_key LIKE 'admin-%')"
                )
            )
            # Auto-référence `RESTRICT` : on détache avant d'effacer.
            await connection.execute(
                text("UPDATE content_nodes SET parent_id = NULL WHERE source_key LIKE 'admin-%'")
            )
            await connection.execute(
                text("DELETE FROM content_nodes WHERE source_key LIKE 'admin-%'")
            )
    finally:
        await engine.dispose()


@pytest.fixture()
async def clean_tree(auth_env) -> AsyncIterator[None]:  # noqa: ANN001
    """Comptes de test créés + base de développement remise au seed."""
    assert auth_env["users"], "comptes de test indisponibles : base injoignable ?"
    await _reset_tree()
    yield
    await _reset_tree()


def test_arbre_admin_lit_tous_les_noeuds(client: TestClient, clean_tree: None) -> None:
    """L'administration voit l'arbre complet du seed, dans la forme du contrat."""
    login_admin(client, ADMIN)
    response = client.get(TREE)
    assert response.status_code == 200, response.text
    families = response.json()["families"]
    assert len(families) == 2
    counts = _flatten(families)
    assert len(counts["domain"]) == 10
    assert len(counts["group"]) == 20
    assert len(counts.get("service", [])) == 94
    assert all(family["status"] == "published" for family in families)
    assert all(family["source_key"] for family in families)


def test_aller_retour_creation_renommage_deplacement_publication(
    client: TestClient,
    clean_tree: None,
) -> None:
    """Créer → renommer → déplacer → publier → désactiver → supprimer."""
    login_admin(client, ADMIN)
    headers = _csrf(client)
    family = _create(client, "family", None, f"Famille {_title()}")
    domain = _create(client, "domain", family["id"], f"Domaine {_title()}")
    assert family["status"] == "draft"
    assert family["is_active"] is False

    # Le brouillon n'apparaît pas côté public.
    public_before = client.get(PUBLIC_TREE).json()["families"]
    assert family["id"] not in _ids(public_before)

    # Déplacement sous une autre famille, avec rang explicite.
    other = next(item for item in client.get(TREE).json()["families"] if item["id"] != family["id"])
    moved = client.post(
        f"{API_PREFIX}/admin/tree/{domain['id']}/move",
        json={"new_parent_id": other["id"], "position": 99},
        headers=headers,
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["parent_id"] == other["id"]
    assert moved.json()["position"] == 99

    # Renommage français + ancre ; `source_key` ne bouge pas.
    slug = f"domaine-{uuid.uuid4().hex[:6]}"
    renamed = client.put(
        f"{API_PREFIX}/admin/content/node/{domain['id']}/translation/fr",
        json={"data": {"title": "Domaine renommé", "slug": slug, "intro": "Intro"}},
        headers=headers,
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["translations"]["fr"]["title"] == "Domaine renommé"
    assert renamed.json()["source_key"] == domain["source_key"]

    versions = client.get(f"{API_PREFIX}/admin/content/node/{domain['id']}/versions").json()
    assert versions
    # La première écriture archive l'état d'origine (création) : version 1.
    assert versions[0]["version_num"] == 1
    assert versions[0]["author_name"]
    assert versions[0]["data"]["title"] == domain["translations"]["fr"]["title"]

    restored = client.post(
        f"{API_PREFIX}/admin/content/node/{domain['id']}/restore/{versions[-1]['id']}",
        headers=headers,
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["translations"]["fr"]["title"] == domain["translations"]["fr"]["title"]

    # Activation : publication immédiate, visible du public sous sa nouvelle famille.
    active = _publish(client, domain["id"])
    assert active["status"] == "published"
    public_after = _flatten(client.get(PUBLIC_TREE).json()["families"])
    assert domain["id"] in {item["id"] for item in public_after["domain"]}

    # Désactivation : le nœud sort du public (statut brouillon).
    inactive = client.patch(
        f"{API_PREFIX}/admin/tree/{domain['id']}", json={"is_active": False}, headers=headers
    )
    assert inactive.json()["status"] == "draft"
    public_hidden = _flatten(client.get(PUBLIC_TREE).json()["families"])
    assert domain["id"] not in {item["id"] for item in public_hidden["domain"]}

    assert (
        client.delete(f"{API_PREFIX}/admin/tree/{domain['id']}", headers=headers).status_code == 204
    )
    assert (
        client.delete(f"{API_PREFIX}/admin/tree/{family['id']}", headers=headers).status_code == 204
    )
    # Suppression logique : les nœuds quittent l'arbre d'administration.
    remaining = _ids(client.get(TREE).json()["families"])
    assert domain["id"] not in remaining
    assert family["id"] not in remaining


def test_renommage_de_famille_redirige_tous_ses_domaines(
    client: TestClient, clean_tree: None
) -> None:
    """Famille renommée : 301 de l'ancienne URL et de celles de ses domaines, FR puis EN."""
    login_admin(client, ADMIN)
    family = _create(client, "family", None, f"Famille {_title()}")
    domain = _create(client, "domain", family["id"], f"Domaine {_title()}")

    for lang in ("fr", "en"):
        old_family = family["translations"][lang]["slug"]
        old_domain = domain["translations"][lang]["slug"]
        new_family = f"famille-renommee-{lang}-{uuid.uuid4().hex[:6]}"
        response = client.put(
            f"{API_PREFIX}/admin/content/node/{family['id']}/translation/{lang}",
            json={"data": {"title": f"Famille renommée {lang}", "slug": new_family}},
            headers=_csrf(client),
        )
        assert response.status_code == 200, response.text

        rows = _redirects(family["id"], domain["id"])
        assert rows[f"/{lang}/services/{old_family}"] == (f"/{lang}/services/{new_family}", 301)
        assert rows[f"/{lang}/services/{old_family}/{old_domain}"] == (
            f"/{lang}/services/{new_family}/{old_domain}",
            301,
        )


def test_deplacement_de_domaine_redirige_l_ancienne_url(
    client: TestClient, clean_tree: None
) -> None:
    """Domaine déplacé : 301 de `/<lang>/services/<A>/<d>` vers la nouvelle famille, FR et EN."""
    login_admin(client, ADMIN)
    family_a = _create(client, "family", None, f"Famille A {_title()}")
    family_b = _create(client, "family", None, f"Famille B {_title()}")
    domain = _create(client, "domain", family_a["id"], f"Domaine {_title()}")

    moved = client.post(
        f"{API_PREFIX}/admin/tree/{domain['id']}/move",
        json={"new_parent_id": family_b["id"]},
        headers=_csrf(client),
    )
    assert moved.status_code == 200, moved.text

    rows = _redirects(domain["id"])
    for lang in ("fr", "en"):
        slug_a = family_a["translations"][lang]["slug"]
        slug_b = family_b["translations"][lang]["slug"]
        slug_d = domain["translations"][lang]["slug"]
        assert rows[f"/{lang}/services/{slug_a}/{slug_d}"] == (
            f"/{lang}/services/{slug_b}/{slug_d}",
            301,
        )


def test_suppression_refusee_si_le_noeud_a_des_enfants(
    client: TestClient, clean_tree: None
) -> None:
    """Un nœud parent n'est pas supprimable sans cascade confirmée."""
    login_admin(client, ADMIN)
    family = _create(client, "family", None, f"Famille {_title()}")
    _create(client, "domain", family["id"], f"Domaine {_title()}")
    response = client.delete(f"{API_PREFIX}/admin/tree/{family['id']}", headers=_csrf(client))
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "CONFLICT"


def test_suppression_en_cascade_reservee_a_un_administrateur(
    client: TestClient, clean_tree: None
) -> None:
    """`cascade=true` exige un rôle admin, même pour un brouillon."""
    login_admin(client, EDITOR)
    family = _create(client, "family", None, f"Famille {_title()}")
    _create(client, "domain", family["id"], f"Domaine {_title()}")
    response = client.delete(
        f"{API_PREFIX}/admin/tree/{family['id']}?cascade=true", headers=_csrf(client)
    )
    assert response.status_code == 403, response.text
    assert response.json()["code"] == "FORBIDDEN"


def test_dernier_noeud_publie_de_son_niveau_refuse(client: TestClient, clean_tree: None) -> None:
    """Le dernier nœud publié d'un niveau ne peut pas être retiré (pas de type vide)."""
    login_admin(client, ADMIN)
    family = _create(client, "family", None, f"Famille {_title()}")
    _publish(client, family["id"])

    # Les deux familles du seed sont archivées le temps du test ; `clean_tree`
    # les réactive à la sortie, même en cas d'échec.
    _set_seed_families("archived")
    try:
        response = client.delete(f"{API_PREFIX}/admin/tree/{family['id']}", headers=_csrf(client))
    finally:
        _set_seed_families("published")

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "LAST_NODE"


def test_suppression_logique_restaurable(client: TestClient, clean_tree: None) -> None:
    """Famille publiée supprimée en cascade : 301 vers /services, versions gardées, restauration."""
    login_admin(client, ADMIN)
    headers = _csrf(client)
    family = _create(client, "family", None, f"Famille {_title()}")
    domain = _create(client, "domain", family["id"], f"Domaine {_title()}")
    _publish(client, family["id"])
    _publish(client, domain["id"])
    old_path = f"/fr/services/{family['translations']['fr']['slug']}"

    response = client.delete(
        f"{API_PREFIX}/admin/tree/{family['id']}?cascade=true", headers=headers
    )
    assert response.status_code == 204, response.text
    remaining = _ids(client.get(TREE).json()["families"])
    assert family["id"] not in remaining
    assert domain["id"] not in remaining
    # Le public ne voit plus la famille.
    assert family["id"] not in _ids(client.get(PUBLIC_TREE).json()["families"])

    # La famille publiée laisse une 301 vers la liste des services.
    assert _redirects(family["id"])[old_path] == ("/fr/services", 301)

    # Ni la ligne ni ses versions ne sont perdues : la restauration repart de là.
    versions = client.get(f"{API_PREFIX}/admin/content/node/{family['id']}/versions")
    assert versions.status_code == 200, versions.text

    # Restauration : statut d'avant la suppression (publié), descendance comprise.
    restored = _restore(client, family["id"])
    assert restored["status"] == "published"
    assert family["id"] in _ids(client.get(TREE).json()["families"])
    assert domain["id"] in _ids(client.get(PUBLIC_TREE).json()["families"])

    # L'ancienne URL répond de nouveau en 200, FR et EN, sans redirection.
    for lang in ("fr", "en"):
        family_slug = family["translations"][lang]["slug"]
        domain_slug = domain["translations"][lang]["slug"]
        assert _status(client, f"/familles/{family_slug}", lang) == 200
        assert _status(client, f"/domains/{domain_slug}", lang) == 200
        assert f"/{lang}/services/{family_slug}" not in _redirects(family["id"], domain["id"])


def test_restauration_refusee_si_le_noeud_n_est_pas_archive(
    client: TestClient, clean_tree: None
) -> None:
    """Seul un nœud archivé se restaure : `PATCH {is_active}` ne fait pas ce travail."""
    login_admin(client, ADMIN)
    family = _create(client, "family", None, f"Famille {_title()}")
    response = client.post(f"{API_PREFIX}/admin/tree/{family['id']}/restore", headers=_csrf(client))
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "CONFLICT"


def test_restauration_refusee_si_le_parent_est_archive(
    client: TestClient, clean_tree: None
) -> None:
    """Un domaine ne se restaure pas sous une famille archivée (pas de nœud orphelin)."""
    login_admin(client, ADMIN)
    family = _create(client, "family", None, f"Famille {_title()}")
    domain = _create(client, "domain", family["id"], f"Domaine {_title()}")
    _publish(client, family["id"])
    _publish(client, domain["id"])
    deleted = client.delete(
        f"{API_PREFIX}/admin/tree/{family['id']}?cascade=true", headers=_csrf(client)
    )
    assert deleted.status_code == 204, deleted.text

    refused = client.post(f"{API_PREFIX}/admin/tree/{domain['id']}/restore", headers=_csrf(client))
    assert refused.status_code == 409, refused.text

    # Restaurer la famille restaure aussi le domaine, dans le même mouvement.
    assert _restore(client, family["id"])["status"] == "published"
    assert domain["id"] in _ids(client.get(TREE).json()["families"])


def test_editeur_ne_change_pas_l_ancre_d_une_famille(client: TestClient, clean_tree: None) -> None:
    """Le slug d'une famille/domaine est réservé aux rôles admin."""
    login_admin(client, EDITOR)
    family = client.get(TREE).json()["families"][0]
    response = client.put(
        f"{API_PREFIX}/admin/content/node/{family['id']}/translation/fr",
        json={"data": {"title": family["translations"]["fr"]["title"], "slug": "ancre-editeur"}},
        headers=_csrf(client),
    )
    assert response.status_code == 403, response.text
