"""Builds companies and people through the real API."""
import uuid
from contextlib import contextmanager
from types import SimpleNamespace

from sqlalchemy import text

from app import create_app
from app.core.authentication import passwords
from app.core.authorization import registry
from app.extensions import db
from app.models.user import User

PASSWORD = "correct horse 42"


def unique(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:8]}"


class Caller:
    """A signed-in person on their own device."""

    def __init__(self, app, email, password=PASSWORD, client="mobile", company_id=None):
        self.http = app.test_client()
        self.email = email
        self.company_id = company_id
        response = self.http.post("/api/auth/login", json={
            "email": email, "password": password, "client": client,
        })
        assert response.status_code == 200, response.json
        self.tokens = response.json["data"]

    def __call__(self, method, path, json=None, company_id=None, **kwargs):
        headers = {"Authorization": f"Bearer {self.tokens['access_token']}"}
        company_id = company_id or self.company_id
        if company_id:
            headers["X-Company-Id"] = str(company_id)
        return self.http.open(f"/api/{path}", method=method, json=json,
                              headers=headers, **kwargs)

    def ok(self, method, path, json=None, **kwargs):
        response = self(method, path, json, **kwargs)
        assert response.status_code in (200, 201), response.json
        return response.json["data"]


def token_from(link: dict) -> str:
    return link["url"].split("#token=")[1]


def set_password(app, link, password=PASSWORD):
    response = app.test_client().post("/api/auth/reset-password", json={
        "token": token_from(link), "password": password,
    })
    assert response.status_code == 200, response.json


def super_admin(app) -> Caller:
    email = unique("root") + "@example.com"
    with app.app_context():
        db.session.add(User(email=email, full_name="Root", is_super_admin=True,
                            password_hash=passwords.hash_password(PASSWORD)))
        db.session.commit()
    return Caller(app, email)


def add_user(app, admin: Caller, **fields) -> Caller:
    email = unique("user") + "@example.com"
    created = admin.ok("POST", "users", {"email": email, "full_name": "Some User"} | fields)
    set_password(app, created["password_link"])
    caller = Caller(app, email)
    caller.id = created["user"]["id"]
    return caller


def company(app, root: Caller) -> SimpleNamespace:
    """A company with an admin, a project and a normal user."""
    row = root.ok("POST", "companies", {"code": unique("C"), "name": unique("Company ")})
    email = unique("admin") + "@example.com"
    created = root.ok("POST", f"companies/{row['id']}/admins",
                      {"email": email, "full_name": "Admin"})
    set_password(app, created["password_link"])
    admin = Caller(app, email)
    admin.id = created["user"]["id"]
    project = root.ok("POST", "projects", {"code": unique("P"), "name": "Tower"},
                      company_id=row["id"])
    return SimpleNamespace(id=row["id"], row=row, admin=admin, project=project,
                           user=add_user(app, admin))


def give_roles(admin: Caller, user_id, *roles) -> None:
    """roles: (permissions, project_id or None). Replaces the person's roles."""
    assignments = []
    for permissions, project_id in roles:
        role = admin.ok("POST", "roles", {"name": unique("Role "), "permissions": permissions})
        assignments.append({"role_id": role["id"], "project_id": project_id})
    version = admin.ok("GET", f"users/{user_id}/assignments")["row_version"]
    admin.ok("PUT", f"users/{user_id}/assignments",
             {"assignments": assignments, "row_version": version})


@contextmanager
def app_with_module(owner_engine, blueprint, name: str, actions):
    """An app that also has a made-up business module, removed afterwards."""
    from app import modules

    registry.register(registry.ModulePermissions(
        module=name, label=name.title(), administrative=False, by_project=True,
        actions={action: action for action in actions},
    ))
    with owner_engine.begin() as connection:
        for action in actions:
            connection.execute(
                text("INSERT INTO permissions (id, module, action) VALUES (:id, :m, :a)"),
                {"id": uuid.uuid4(), "m": name, "a": action})
    original = modules.register_modules
    modules.register_modules = lambda api: (original(api), api.register_blueprint(blueprint))
    try:
        yield create_app({"PROPAGATE_EXCEPTIONS": False})
    finally:
        modules.register_modules = original
        registry._modules.pop(name)
        with owner_engine.begin() as connection:
            connection.execute(text(
                "DELETE FROM role_permissions USING permissions p "
                "WHERE p.id = permission_id AND p.module = :m"), {"m": name})
            connection.execute(text("DELETE FROM permissions WHERE module = :m"), {"m": name})
