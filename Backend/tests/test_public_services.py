"""Tests publics de l'arbre des services (EF-101/102).

Couvre la forme complète semée — 2 familles, 10 domaines, 20 groupes,
94 prestations —, les clés stables `source_key`, le bilingue FR/EN et les
routes de détail famille/domaine avec leur 404.
"""

from __future__ import annotations

from conftest import API_PREFIX
from fastapi.testclient import TestClient

TREE = f"{API_PREFIX}/services-tree"
FAMILIES = f"{API_PREFIX}/familles"
DOMAINS = f"{API_PREFIX}/domains"


def test_services_tree_shape(client: TestClient, seeded_db: None) -> None:
    response = client.get(TREE, params={"lang": "fr"})
    assert response.status_code == 200
    body = response.json()
    families = body["families"]
    assert [family["source_key"] for family in families] == ["accompagnement", "audit-externe"]
    assert [family["title"] for family in families] == ["Accompagnement", "Audit externe"]

    domains = [domain for family in families for domain in family["domains"]]
    groups = [group for domain in domains for group in domain["groups"]]
    services = [service for group in groups for service in group["services"]]
    assert len(domains) == 10
    assert len(groups) == 20
    assert len(services) == 94

    assert all(family["intro"] for family in families)
    assert all(domain["intro"] for domain in domains)
    assert all(group["intro"] for group in groups)
    assert all(
        set(group) >= {"id", "source_key", "slug", "title", "intro", "services"} for group in groups
    )
    assert all(service["title"] for service in services)


def test_services_tree_english_and_etag(client: TestClient, seeded_db: None) -> None:
    response = client.get(TREE, params={"lang": "en"})
    assert response.status_code == 200
    body = response.json()
    assert body["lang"] == "en"
    assert body["families"][0]["title"] == "Support"
    assert body["families"][0]["domains"][0]["title"] == "Governance"
    assert body["families"][0]["domains"][0]["source_key"] == "gouvernance"

    etag = response.headers["ETag"]
    cached = client.get(TREE, params={"lang": "en"}, headers={"If-None-Match": etag})
    assert cached.status_code == 304
    assert cached.headers["ETag"] == etag


def test_family_and_domain_detail(client: TestClient, seeded_db: None) -> None:
    family = client.get(f"{FAMILIES}/accompagnement", params={"lang": "fr"})
    assert family.status_code == 200
    family_body = family.json()
    assert family_body["source_key"] == "accompagnement"
    assert len(family_body["domains"]) == 7

    domain = client.get(f"{DOMAINS}/gouvernance", params={"lang": "fr"})
    assert domain.status_code == 200
    body = domain.json()
    assert body["title"] == "Gouvernance"
    assert body["intro"]["value"]
    assert len(body["groups"]) == 2
    assert [group["source_key"] for group in body["groups"]] == [
        "niveau-associes",
        "niveau-administrateurs",
    ]
    assert body["prev"] is None
    assert body["next"]["slug"] == "organisation-strategie"


def test_family_and_domain_unknown(client: TestClient, seeded_db: None) -> None:
    family = client.get(f"{FAMILIES}/inconnue")
    assert family.status_code == 404
    assert family.json()["code"] == "CONTENT_NOT_FOUND"

    domain = client.get(f"{DOMAINS}/inconnu")
    assert domain.status_code == 404
    assert domain.json()["code"] == "CONTENT_NOT_FOUND"
