"""Le contrat `openapi.yaml` est la source de vérité (règle d'or du projet).

Ces tests verrouillent le fait que l'API publie exactement le contrat validé,
et que chaque route implémentée y figure.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import yaml
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import resolve_contract_path


# FastAPI 0.162 conserve les routeurs inclus sous forme paresseuse
# (`_IncludedRouter`) : leurs chemins n'apparaissent pas dans `app.routes`.
# Ce parcours reconstruit les chemins effectifs en appliquant chaque préfixe.
def _effective_paths(routes: list[Any], base: str = "") -> Iterator[str]:
    for route in routes:
        if type(route).__name__ == "_IncludedRouter":
            yield from _effective_paths(route.original_router.routes, route.include_context.prefix)
        elif getattr(route, "routes", None) is not None:
            yield from _effective_paths(route.routes, base)
        elif isinstance(route, APIRoute):
            yield base + route.path


def _normalized(path: str) -> str:
    """Neutralise le nom des paramètres : `{id}` et `{page_id}` sont la même URL."""
    return re.sub(r"\{[^}]+\}", "{}", path)


def _contract() -> dict[str, Any]:
    path = resolve_contract_path(get_settings())
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def test_contract_file_exists_and_is_versioned() -> None:
    path = resolve_contract_path(get_settings())
    assert path.exists(), "Le contrat openapi.yaml doit accompagner le code."
    contract = _contract()
    assert contract["openapi"].startswith("3.1")
    assert contract["servers"][0]["url"] == "/api/v1"


def test_served_schema_is_the_contract(client: TestClient) -> None:
    """`/docs` et les tests de contrat lisent le fichier validé, pas un schema généré."""
    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert response.json() == _contract()


def test_every_implemented_path_is_declared_in_the_contract(client: TestClient) -> None:
    """Aucune route opérationnelle ne peut exister hors contrat.

    Les chemins du contrat sont sans préfixe (`servers[0].url` = `/api/v1`) : on
    retire donc ce préfixe aux routes implémentées avant la comparaison. Les
    noms de paramètres sont normalisés (`{id}` == `{page_id}`) : le contrat est
    la référence publique, le code peut nommer ses variables autrement.
    """
    prefix = get_settings().api_prefix
    implemented = {
        _normalized(path[len(prefix) :])  # noqa: E203 - découpe explicite du préfixe
        for path in _effective_paths(client.app.routes)
        if path.startswith(prefix)
    }
    # Garde anti-vide : sans elle, un changement de FastAPI rendrait ce test
    # vert sans qu'il n'ait comparé la moindre route (régression constatée).
    assert implemented, "Aucune route effective détectée : garde-fou inopérant."

    contract_paths = {_normalized(path) for path in _contract()["paths"]}
    undeclared = implemented - contract_paths
    assert not undeclared, f"Routes absentes du contrat : {sorted(undeclared)}"


def test_contract_has_no_duplicate_operation_ids() -> None:
    operation_ids = [
        operation["operationId"]
        for operations in _contract()["paths"].values()
        for method, operation in operations.items()
        if method in {"get", "post", "put", "patch", "delete"}
    ]

    assert len(operation_ids) == len(set(operation_ids))
