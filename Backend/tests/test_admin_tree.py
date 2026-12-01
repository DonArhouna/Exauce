"""Administration de l'arbre des services — aller-retour contre l'API réelle.

Couvre : lecture complète, création, renommage avec ancre, déplacement,
publication/désactivation, versions et restauration, `source_key` figée,
suppression et plancher de parité, refus d'ancre pour un éditeur. Chaque
création est nettoyée en fin de test.
"""

from __future__ import annotations

import uuid
from typing import Any

from conftest import API_PREFIX, login_admin
from fastapi.testclient import TestClient

TREE = f"{API_PREFIX}/admin/content/tree"
PUBLIC_TREE = f"{API_PREFIX}/services-tree"
#: `auth-root` (super_admin) est pré-enrôlé TOTP ; `auth-admin` exigerait un
#: enrôlement MFA que `login_admin` ne joue pas.
ADMIN = "auth-root@exauceac.com"
EDITOR = "auth-editor@exauceac.com"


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


def test_arbre_admin_lit_tous_les_noeuds(client: TestClient, auth_env) -> None:  # noqa: ANN001
    """L'administration voit l'arbre complet, dans la forme du contrat."""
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
    auth_env,  # noqa: ANN001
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
    assert family["id"] not in {item["id"] for item in public_before}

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
    active = client.patch(
        f"{API_PREFIX}/admin/tree/{domain['id']}", json={"is_active": True}, headers=headers
    )
    assert active.status_code == 200, active.text
    assert active.json()["status"] == "published"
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


def test_plancher_de_parite_refuse_la_suppression(client: TestClient, auth_env) -> None:  # noqa: ANN001
    """Une prestation publiée ne peut pas faire passer le public sous 94."""
    login_admin(client, ADMIN)
    families = client.get(TREE).json()["families"]
    service = families[0]["domains"][0]["groups"][0]["services"][0]
    response = client.delete(f"{API_PREFIX}/admin/tree/{service['id']}", headers=_csrf(client))
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "PARITY_GUARD"


def test_editeur_ne_change_pas_l_ancre_d_une_famille(client: TestClient, auth_env) -> None:  # noqa: ANN001
    """Le slug d'une famille/domaine est réservé aux rôles admin."""
    login_admin(client, EDITOR)
    family = client.get(TREE).json()["families"][0]
    response = client.put(
        f"{API_PREFIX}/admin/content/node/{family['id']}/translation/fr",
        json={"data": {"title": family["translations"]["fr"]["title"], "slug": "ancre-editeur"}},
        headers=_csrf(client),
    )
    assert response.status_code == 403, response.text
