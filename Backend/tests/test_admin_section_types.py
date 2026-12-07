"""Tests du catalogue `GET /admin/section-types` (EF-501).

Couvre : 401 sans session, 403 sans `pages:view`, 23 types triés par code,
deux types non éditables, schémas complets (`type`, `title`, `x-widget`,
`x-site-key`, `items`) et `stats.items[].value` en lecture seule.
"""

from __future__ import annotations

from typing import Any

from conftest import API_PREFIX, login_admin
from fastapi.testclient import TestClient

SECTION_TYPES = f"{API_PREFIX}/admin/section-types"
EDITOR = "auth-editor@exauceac.com"
#: `admin` porte `pages:publish` + `pages:review`, pas `pages:view` : 403 attendu.
ADMIN = "auth-manager@exauceac.com"


def _assert_fields_complete(properties: dict[str, Any], path: str) -> None:
    for key, schema in properties.items():
        where = f"{path}.{key}"
        assert schema["type"] in {"string", "array"}, where
        assert schema["title"], where
        assert schema["x-widget"] in {"text", "textarea", "list"}, where
        assert schema["x-site-key"], where
        if schema["type"] == "array":
            assert schema["x-widget"] == "list", where
            assert schema["items"]["type"] == "object", where
            _assert_fields_complete(schema["items"]["properties"], where)
        else:
            assert schema["x-widget"] in {"text", "textarea"}, where


def test_section_types_require_session(client: TestClient) -> None:
    response = client.get(SECTION_TYPES)
    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHENTICATED"


def test_section_types_require_permission(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    response = client.get(SECTION_TYPES)
    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


def test_section_types_catalogue(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)
    response = client.get(SECTION_TYPES)
    assert response.status_code == 200

    items = response.json()["items"]
    assert len(items) == 23
    codes = [item["code"] for item in items]
    assert codes == sorted(codes)
    assert {item["code"] for item in items if not item["editable"]} == {
        "page_header",
        "coming_soon",
    }

    for item in items:
        assert item["label"] != item["code"], item["code"]
        assert item["code"] in item["label"], item["code"]
        assert item["usage"], item["code"]
        assert item["config_schema"]["type"] == "object"

        schema = item["translation_schema"]
        assert schema["type"] == "object"
        assert schema["title"] == item["label"]
        if not item["editable"]:
            assert schema["properties"] == {}, item["code"]
            continue
        assert schema["properties"], item["code"]
        _assert_fields_complete(schema["properties"], item["code"])

    stats = next(item for item in items if item["code"] == "stats")
    value = stats["translation_schema"]["properties"]["items"]["items"]["properties"]["value"]
    assert value["readOnly"] is True
