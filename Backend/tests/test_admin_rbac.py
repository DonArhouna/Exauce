"""Tests rôles et registre de permissions — `/admin/roles`, `/admin/permissions`.

Lecture seule en v1 : le contrat n'ouvre pas d'écriture (divergence mock
consignée). Couvre : 401/403, liste des six rôles semés avec permissions,
registre des permissions, rôle `viewer` sans permission.
"""

from __future__ import annotations

from conftest import API_PREFIX, login_admin
from fastapi.testclient import TestClient

ADMIN = "auth-manager@exauceac.com"
EDITOR = "auth-editor@exauceac.com"

ROLES = f"{API_PREFIX}/admin/roles"
PERMISSIONS = f"{API_PREFIX}/admin/permissions"


async def test_roles_require_session(client: TestClient) -> None:
    assert client.get(ROLES).status_code == 401
    assert client.get(PERMISSIONS).status_code == 401


async def test_roles_require_permission(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, EDITOR)  # editor n'a ni users:view ni settings:view
    assert client.get(ROLES).status_code == 403
    assert client.get(PERMISSIONS).status_code == 403


async def test_list_roles(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    response = client.get(ROLES)
    assert response.status_code == 200
    roles = {role["code"]: role for role in response.json()}
    assert set(roles) == {
        "super_admin",
        "admin",
        "editor",
        "reviewer",
        "crm",
        "viewer",
    }
    # Permissions effectives jointes, ordre stable.
    assert roles["viewer"]["permissions"] == []
    admin_permissions = roles["admin"]["permissions"]
    assert admin_permissions, "le rôle admin doit porter des permissions"
    assert all(
        {"id", "module", "action", "lang"} == set(permission)
        for permission in admin_permissions
    )
    assert {"module": "users", "action": "edit", "lang": None} in (
        {"module": p["module"], "action": p["action"], "lang": p["lang"]}
        for p in admin_permissions
    )
    assert roles["super_admin"]["permissions"]
    assert len(roles["super_admin"]["permissions"]) > len(admin_permissions)


async def test_list_permissions_registry(client: TestClient, auth_env) -> None:  # noqa: ANN001
    login_admin(client, ADMIN)
    response = client.get(PERMISSIONS)
    assert response.status_code == 200
    permissions = response.json()
    assert permissions, "le registre semé n'est pas vide"
    modules = {permission["module"] for permission in permissions}
    assert {"settings", "users", "audit", "leads"} <= modules
