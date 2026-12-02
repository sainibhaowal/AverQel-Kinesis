import asyncio
from types import SimpleNamespace

import pytest

from app.auth.rbac import PERMISSIONS_BY_ROLE, require_permissions, resolve_permissions
from app.core.errors import ApiError

pytestmark = pytest.mark.unit_no_db


def test_editor_has_advanced_document_organization_permissions() -> None:
    user_permissions = PERMISSIONS_BY_ROLE["user"]
    editor_permissions = PERMISSIONS_BY_ROLE["editor"]

    assert "documents:organization:basic" in user_permissions
    assert "documents:organization:advanced" not in user_permissions
    assert "documents:organization:advanced" in editor_permissions
    assert editor_permissions > user_permissions


def test_user_does_not_receive_admin_permissions() -> None:
    user_permissions = PERMISSIONS_BY_ROLE["user"]
    admin_permissions = PERMISSIONS_BY_ROLE["admin"]

    assert "documents:delete" in user_permissions
    assert "documents:organization:admin" not in user_permissions
    assert "documents:organization:admin" not in PERMISSIONS_BY_ROLE["editor"]
    assert "documents:organization:admin" in admin_permissions
    assert not any(permission.startswith("admin:") for permission in user_permissions)
    assert admin_permissions - user_permissions


@pytest.mark.parametrize("role", ["user", "reader", "member", "editor", "admin", "super_admin"])
def test_deepspace_conversation_routes_are_available_to_normal_app_roles(role: str) -> None:
    permissions = resolve_permissions(roles=frozenset({role}))

    assert "conversations:read" in permissions
    assert "conversations:write" in permissions


def test_conversation_write_permission_is_not_implied_by_service_role_or_query_scope() -> None:
    guard = require_permissions("conversations:write")
    auth = SimpleNamespace(roles=frozenset({"service"}), permissions=frozenset({"queries:run"}))

    with pytest.raises(ApiError) as error:
        asyncio.run(guard(auth=auth))

    assert error.value.status_code == 403
    assert error.value.details["missing_permissions"] == ["conversations:write"]


def test_user_role_passes_read_and_write_permission_dependencies() -> None:
    auth = SimpleNamespace(roles=frozenset({"user"}), permissions=frozenset())

    for permission in ("conversations:read", "conversations:write"):
        assert asyncio.run(require_permissions(permission)(auth=auth)) is auth


def test_wildcard_scope_alone_does_not_grant_conversation_write() -> None:
    guard = require_permissions("conversations:write")
    auth = SimpleNamespace(roles=frozenset(), permissions=frozenset({"*"}))

    with pytest.raises(ApiError) as error:
        asyncio.run(guard(auth=auth))

    assert error.value.details["missing_permissions"] == ["conversations:write"]


def test_explicit_api_key_conversation_scope_is_respected() -> None:
    guard = require_permissions("conversations:write")
    auth = SimpleNamespace(roles=frozenset(), permissions=frozenset({"conversations:write"}))

    assert asyncio.run(guard(auth=auth)) is auth


def test_local_admin_role_has_conversation_permissions_without_wildcard_bypass() -> None:
    permissions = resolve_permissions(
        roles=frozenset({"admin"}),
        direct_permissions=frozenset({"*"}),
    )

    assert "conversations:read" in permissions
    assert "conversations:write" in permissions
    assert "*" in permissions
