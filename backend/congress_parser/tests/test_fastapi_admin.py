from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from congress_fastapi.routes.admin import router
from congress_fastapi.utils import admin


@pytest.fixture(autouse=True)
def users(monkeypatch):
    users = {
        "admin-token": SimpleNamespace(role="admin"),
        "user-token": SimpleNamespace(role="user"),
    }
    monkeypatch.setattr(admin, "get_session_user", users.get)


@pytest.mark.parametrize(
    "header, status",
    [
        (None, 401),
        ("", 401),
        ("Bearer", 401),
        ("Bearer ", 401),
        ("Bearer unknown", 401),
        ("Basic admin-token", 401),
        ("admin-token", 401),
        ("Bearer user-token", 403),
    ],
)
def test_refuses_everyone_else(header, status):
    with pytest.raises(HTTPException) as error:
        admin.require_admin(header)
    assert error.value.status_code == status


def test_lets_an_admin_through():
    assert admin.require_admin("Bearer admin-token").role == "admin"


def test_every_admin_route_requires_an_admin():
    assert router.routes
    for route in router.routes:
        checks = [dependency.call for dependency in route.dependant.dependencies]
        assert admin.require_admin in checks, route.path
