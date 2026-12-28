import pytest
from sqlalchemy import select

from app.core.authorization import registry
from app.extensions import db
from app.models.audit_log import AuditLog
from app.models.permission import Permission
from tests.helpers import add_user, company, give_roles, unique


@pytest.fixture(scope="module")
def firm(app, root):
    firm = company(app, root)
    firm.second = root.ok("POST", "projects", {"code": unique("Q"), "name": "Bridge"},
                          company_id=firm.id)
    return firm


@pytest.fixture
def member(app, firm):
    return add_user(app, firm.admin)


def join(firm, member, project):
    firm.admin.ok("POST", f"projects/{project['id']}/members", {"user_id": member.id})


def edit_body(row):
    names = ("full_name", "phone", "job_title", "department_id", "reports_to_user_id",
             "row_version")
    return {name: row[name] for name in names}


def test_declared_permissions_match_the_database(ctx):
    stored = {row.key for row in db.session.scalars(select(Permission))}
    declared = {f"{m.module}.{a}" for m in registry.catalogue() for a in m.actions}
    assert stored == declared, "add new permissions in a migration"


def test_role_life(firm, member):
    admin, name = firm.admin, unique("Clerk ")
    role = admin.ok("POST", "roles", {"name": name, "permissions": ["users.view"]})
    assert admin("POST", "roles", {"name": name.upper()}).status_code == 409
    assert admin("POST", "roles", {"name": "X", "permissions": ["users.fly"]}).status_code == 422
    renamed = admin.ok("PUT", f"roles/{role['id']}",
                       {"name": name + "2", "row_version": role["row_version"]})
    stale = {"permissions": [], "row_version": role["row_version"]}
    assert admin("PUT", f"roles/{role['id']}/permissions", stale).status_code == 409
    changed = admin.ok("PUT", f"roles/{role['id']}/permissions", {
        "permissions": ["users.view", "projects.edit"], "row_version": renamed["row_version"]})
    assert changed["permissions"] == ["projects.edit", "users.view"]
    assert changed["row_version"] > renamed["row_version"]

    version = admin.ok("GET", f"users/{member.id}/assignments")["row_version"]
    path = f"users/{member.id}/assignments"
    one = {"assignments": [{"role_id": role["id"]}] * 2, "row_version": version}
    saved = admin.ok("PUT", path, one)
    assert len(saved["assignments"]) == 1  # given twice, stored once
    assert admin("PUT", path, one).status_code == 409  # old version
    assert admin("GET", f"users?role_id={role['id']}").json["meta"]["total"] == 1
    assert admin("DELETE", f"roles/{role['id']}").json["error"]["code"] == "ROLE_IN_USE"
    admin.ok("PUT", path, {"assignments": [], "row_version": saved["row_version"]})
    admin.ok("DELETE", f"roles/{role['id']}")
    assert admin("GET", f"roles/{role['id']}").status_code == 404


def test_company_role_works_at_once_and_ends_at_once(firm, member):
    assert member("GET", "users").status_code == 403
    give_roles(firm.admin, member.id, (["users.view"], None))
    assert member("GET", "users").status_code == 200
    body = {"email": unique("u") + "@example.com", "full_name": "U"}
    assert member("POST", "users", body).status_code == 403
    give_roles(firm.admin, member.id, (["users.create"], None))
    assert member("GET", "users").status_code == 403
    assert member("POST", "users", body).status_code == 201


def test_project_role_counts_only_in_its_project(firm, member):
    first, second = firm.project, firm.second
    join(firm, member, first)
    join(firm, member, second)
    give_roles(firm.admin, member.id, (["projects.edit"], first["id"]))
    row = member.ok("GET", f"projects/{first['id']}")
    assert member("PUT", f"projects/{first['id']}",
                  {"name": "Tower", "row_version": row["row_version"]}).status_code == 200
    # Belongs to the second project too, but may only look at it.
    assert member("GET", f"projects/{second['id']}").status_code == 200
    assert member("PUT", f"projects/{second['id']}",
                  {"name": "X", "row_version": 1}).status_code == 403
    assert member("GET", f"projects/{first['id']}/members").status_code == 403
    mine = member.ok("GET", "permissions/mine")
    assert mine["company"] == []
    assert mine["projects"] == [{"project_id": first["id"], "permissions": ["projects.edit"]}]


def test_company_level_permission_in_a_project_role_has_no_effect(firm, member):
    join(firm, member, firm.project)
    give_roles(firm.admin, member.id, (["users.view"], firm.project["id"]))
    assert member("GET", "users").status_code == 403


def test_company_wide_project_view(firm, member):
    assert member.ok("GET", "projects") == []
    give_roles(firm.admin, member.id, (["projects.view"], None))
    assert {p["id"] for p in member.ok("GET", "projects")} == {
        firm.project["id"], firm.second["id"]}


def test_project_role_needs_membership_and_ends_with_it(firm, member):
    path = f"users/{member.id}/assignments"
    role = firm.admin.ok("POST", "roles", {"name": unique("R"),
                                           "permissions": ["projects.configure"]})
    version = firm.admin.ok("GET", path)["row_version"]
    body = {"assignments": [{"role_id": role["id"], "project_id": firm.project["id"]}],
            "row_version": version}
    assert "to the project" in firm.admin("PUT", path, body).text
    join(firm, member, firm.project)
    firm.admin.ok("PUT", path, body)
    members = f"projects/{firm.project['id']}/members"
    assert member("GET", members).status_code == 200
    firm.admin.ok("DELETE", f"{members}/{member.id}")
    join(firm, member, firm.project)
    assert firm.admin.ok("GET", path)["assignments"] == []
    assert member("GET", members).status_code == 403


def test_inactive_project_gives_no_rights(root, firm, member):
    project = root.ok("POST", "projects", {"code": unique("Z"), "name": "Old"},
                      company_id=firm.id)
    join(firm, member, project)
    give_roles(firm.admin, member.id, (["projects.edit"], project["id"]))
    root.ok("POST", f"projects/{project['id']}/deactivate", company_id=firm.id)
    assert member("PUT", f"projects/{project['id']}",
                  {"name": "X", "row_version": 2}).status_code == 403
    assert member.ok("GET", "permissions/mine")["projects"] == []


def test_user_editor_cannot_gain_power(app, firm, member):
    give_roles(firm.admin, member.id, (["users.view", "users.edit", "users.create"], None))
    colleague = add_user(app, firm.admin)
    for path in (f"users/{colleague.id}/password-link",):
        assert member("POST", path).status_code == 403
    assert member("GET", "roles").status_code == 403
    assert member("PUT", f"users/{member.id}/assignments",
                  {"assignments": [], "row_version": 1}).status_code == 403
    for target in (member.id, firm.admin.id):
        row = member.ok("GET", f"users/{target}")
        assert member("PUT", f"users/{target}", edit_body(row)).status_code == 403
    assert member("POST", f"users/{firm.admin.id}/deactivate").status_code == 403
    row = member.ok("GET", f"users/{colleague.id}")
    member.ok("PUT", f"users/{colleague.id}", edit_body(row) | {"job_title": "Fitter"})


def test_roles_of_another_company_are_unreachable(firm, other, member):
    foreign = other.admin.ok("POST", "roles", {"name": unique("R")})
    for method, path, body in (
        ("GET", "", None), ("DELETE", "", None),
        ("PUT", "", {"name": "X", "row_version": 1}),
        ("PUT", "/permissions", {"permissions": [], "row_version": 1}),
    ):
        assert firm.admin(method, f"roles/{foreign['id']}{path}", body).status_code == 404
    assert foreign["id"] not in [r["id"] for r in firm.admin.ok("GET", "roles")]
    path = f"users/{member.id}/assignments"
    version = firm.admin.ok("GET", path)["row_version"]
    for item in ({"role_id": foreign["id"]},):
        reply = firm.admin("PUT", path, {"assignments": [item], "row_version": version})
        assert reply.status_code == 422
    assert firm.admin("GET", f"users/{other.user.id}/assignments").status_code == 404


def test_role_changes_are_audited(app, firm, member):
    give_roles(firm.admin, member.id, (["users.view"], None))
    with app.app_context():
        row = db.session.scalar(select(AuditLog).where(
            AuditLog.action == "user.roles_changed", AuditLog.entity_id == member.id))
        assert row.before == {"roles": []}
        assert row.after["roles"][0]["role"].startswith("Role ")
        assert str(row.actor_id) == firm.admin.id
