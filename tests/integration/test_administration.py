import threading

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.audit_log import AuditLog
from tests.helpers import Caller, add_user, company, give_roles, set_password, unique


def user_body(row, **changes):
    names = ("full_name", "phone", "job_title", "department_id", "reports_to_user_id",
             "row_version")
    return {name: row[name] for name in names} | changes


def test_company_details_and_codes(root):
    code = unique("c")
    row = root.ok("POST", "companies", {
        "code": code, "name": "  Acme  ", "gstin": "19ABCDE1234F1Z5", "pan": "ABCDE1234F",
    })
    assert (row["code"], row["name"]) == (code.upper(), "Acme")
    assert root("POST", "companies", {"code": code, "name": "B"}).status_code == 409
    for bad in ({"gstin": "123"}, {"gstin": "19ABCDE1234F1Z5", "pan": "ZZZZZ1234F"},
                {"name": "  "}, {"name": "a\x00b"}, {"code": "a b"}, {"is_active": False}):
        reply = root("POST", "companies", {"code": unique("c"), "name": "B"} | bad)
        assert reply.status_code == 422, bad


def test_old_version_cannot_overwrite_a_newer_one(root, acme):
    row = root.ok("GET", f"companies/{acme.id}")
    body = {"name": "New name", "row_version": row["row_version"]}
    assert root.ok("PUT", f"companies/{acme.id}", body)["row_version"] == row["row_version"] + 1
    assert root("PUT", f"companies/{acme.id}", body).status_code == 409


def test_settings_belong_to_the_company_admin(acme):
    settings = acme.user.ok("GET", f"companies/{acme.id}/settings")
    assert settings["financial_year_start_month"] == 4
    changed = settings | {"timezone": "Asia/Dubai"}
    assert acme.user("PUT", f"companies/{acme.id}/settings", changed).status_code == 403
    bad = settings | {"timezone": "Mars/Base"}
    assert acme.admin("PUT", f"companies/{acme.id}/settings", bad).status_code == 422
    saved = acme.admin.ok("PUT", f"companies/{acme.id}/settings", changed)
    assert saved["timezone"] == "Asia/Dubai"


def test_deactivated_company_blocks_its_users_at_once(app, root):
    firm = company(app, root)
    root.ok("POST", f"companies/{firm.id}/deactivate")
    assert firm.admin("GET", "projects", company_id=firm.id).status_code == 403
    assert firm.admin.ok("GET", "auth/me")["companies"] == []
    root.ok("POST", f"companies/{firm.id}/activate")
    assert firm.admin("GET", "projects", company_id=firm.id).status_code == 200


def test_admin_can_be_added_and_removed(app, root):
    firm = company(app, root)
    promoted = root.ok("POST", f"companies/{firm.id}/admins", {"email": firm.user.email})
    assert promoted["password_link"] is None
    assert firm.user("GET", "users").status_code == 200
    root.ok("DELETE", f"companies/{firm.id}/admins/{firm.user.id}")
    assert firm.user("GET", "users").status_code == 403
    assert firm.user("GET", "projects").status_code == 200


def test_user_list_searches_and_pages(app, root):
    firm = company(app, root)
    for name in ("Asha 100%", "Bina", "Chitra"):
        firm.admin.ok("POST", "users", {"email": unique("u") + "@example.com",
                                        "full_name": name})
    page = firm.admin("GET", "users?page_size=2&page=2").json
    assert page["meta"] == {"page": 2, "page_size": 2, "total": 5}
    assert [u["full_name"] for u in page["data"]] == ["Bina", "Chitra"]
    # '%' is searched as text, not as a wildcard.
    assert firm.admin("GET", "users?q=%25").json["meta"]["total"] == 1
    assert firm.admin("GET", "users?page_size=1000").status_code == 422


def test_department_and_manager(app, root, other):
    firm = company(app, root)
    admin, user = firm.admin, firm.user
    department = admin.ok("POST", "departments", {"name": "Finance", "head_user_id": user.id})
    assert department["head_name"] == "Some User"
    assert admin("POST", "departments", {"name": "finance"}).status_code == 409
    assert admin("POST", "departments", {"name": "X", "head_user_id": other.user.id}
                 ).status_code == 422

    row = admin.ok("GET", f"users/{user.id}")
    row = admin.ok("PUT", f"users/{user.id}", user_body(
        row, department_id=department["id"], reports_to_user_id=admin.id, job_title="Clerk"))
    assert row["reports_to_user_id"] == admin.id
    assert admin("GET", f"users?department_id={department['id']}").json["meta"]["total"] == 1

    boss = admin.ok("GET", f"users/{admin.id}")
    loop = admin("PUT", f"users/{admin.id}", user_body(boss, reports_to_user_id=user.id))
    assert "own manager" in loop.text
    foreign = admin("PUT", f"users/{user.id}", user_body(row, reports_to_user_id=other.user.id))
    assert foreign.status_code == 422

    closed = admin.ok("PUT", f"departments/{department['id']}", {
        "name": "Finance", "is_active": False, "row_version": department["row_version"]})
    assert closed["head_user_id"] is None
    new = {"email": unique("n") + "@example.com", "full_name": "N",
           "department_id": department["id"]}
    assert admin("POST", "users", new).status_code == 422
    # Someone already in the closed department can still be edited.
    admin.ok("PUT", f"users/{user.id}", user_body(row, job_title="Lead"))


def test_project_members_see_only_their_projects(app, root):
    firm = company(app, root)
    path = f"projects/{firm.project['id']}"
    assert firm.user.ok("GET", "projects") == []
    assert firm.user("GET", path).status_code == 404
    firm.admin.ok("POST", f"{path}/members", {"user_id": firm.user.id})
    assert firm.admin("POST", f"{path}/members", {"user_id": firm.user.id}).status_code == 409
    assert firm.user("GET", path).status_code == 200
    assert [p["id"] for p in firm.user.ok("GET", "auth/me")["companies"][0]["projects"]
            ] == [firm.project["id"]]
    assert firm.admin("GET", f"users?project_id={firm.project['id']}").json["meta"]["total"] == 1
    root.ok("POST", f"{path}/deactivate", company_id=firm.id)
    assert firm.user("GET", path).status_code == 404
    root.ok("POST", f"{path}/activate", company_id=firm.id)
    firm.admin.ok("DELETE", f"{path}/members/{firm.user.id}")
    assert firm.user("GET", path).status_code == 404
    assert firm.admin("DELETE", f"{path}/members/{firm.user.id}").status_code == 404


def test_project_manager_can_find_people_without_seeing_all_users(app, root):
    firm = company(app, root)
    manager, engineer, gone = (add_user(app, firm.admin, full_name=name)
                               for name in ("Mina Manager", "Emil Engineer", "Gone Person"))
    department = firm.admin.ok("POST", "departments", {"name": "Site"})
    row = firm.admin.ok("GET", f"users/{engineer.id}")
    row = firm.admin.ok("PUT", f"users/{engineer.id}", {
        "full_name": "Emil Engineer", "job_title": "Engineer", "row_version": row["row_version"],
        "department_id": department["id"], "reports_to_user_id": manager.id})
    assert (row["department_name"], row["reports_to_name"]) == ("Site", "Mina Manager")
    firm.admin.ok("POST", f"users/{gone.id}/deactivate")
    members = f"projects/{firm.project['id']}/members"
    firm.admin.ok("POST", members, {"user_id": manager.id})
    give_roles(firm.admin, manager.id, (["projects.configure"], firm.project["id"]))

    path = f"projects/{firm.project['id']}/available-members"
    assert manager("GET", "users").status_code == 403
    found = manager.ok("GET", f"{path}?q=emil")
    assert found == [{"id": engineer.id, "full_name": "Emil Engineer", "email": engineer.email,
                      "job_title": "Engineer", "department_name": "Site"}]
    everyone = {person["id"] for person in manager.ok("GET", path)}
    assert everyone == {engineer.id, firm.user.id, firm.admin.id}  # not gone, not the manager
    manager.ok("POST", members, {"user_id": engineer.id})
    assert manager.ok("GET", f"{path}?q=emil") == []
    assert engineer("GET", path).status_code == 403


def test_project_code_cannot_change_and_dates_must_fit(acme):
    path = f"projects/{acme.project['id']}"
    row = acme.admin.ok("GET", path)
    body = {"name": "Tower 2", "row_version": row["row_version"]}
    assert acme.admin("PUT", path, body | {"code": "NEW"}).status_code == 422
    dates = {"start_date": "2027-02-01", "end_date": "2027-01-01"}
    assert acme.admin("PUT", path, body | dates).status_code == 422
    assert acme.admin.ok("PUT", path, body)["name"] == "Tower 2"


def test_deactivated_user_loses_this_company_only(app, root):
    first, second = company(app, root), company(app, root)
    root.ok("POST", "users", {"email": first.user.email, "full_name": "ignored"},
            company_id=second.id)
    first.admin.ok("POST", f"users/{first.user.id}/deactivate")
    assert first.user("GET", "projects", company_id=first.id).status_code == 403
    assert first.user("GET", "projects", company_id=second.id).status_code == 200
    # Only one company is left, so it is chosen without the header.
    assert first.user("GET", "projects").status_code == 200


def test_two_companies_need_the_header(app, root):
    first, second = company(app, root), company(app, root)
    root.ok("POST", "users", {"email": first.user.email, "full_name": "x"},
            company_id=second.id)
    assert first.user("GET", "projects").json["error"]["code"] == "COMPANY_REQUIRED"


def test_locked_account_is_signed_out(app, client, root, acme):
    user = add_user(app, acme.admin)
    root.ok("POST", f"users/{user.id}/lock")
    assert user("GET", "auth/me").status_code == 401
    login = {"email": user.email, "password": "correct horse 42"}
    assert client.post("/api/auth/login", json=login).json["error"]["code"] == "ACCOUNT_LOCKED"
    root.ok("POST", f"users/{user.id}/unlock")
    Caller(app, user.email)


def test_simultaneous_edits_save_only_one(app, acme):
    row = acme.admin.ok("GET", f"users/{acme.user.id}")
    statuses, start = [], threading.Barrier(2)
    callers = [Caller(app, acme.admin.email) for _ in range(2)]

    def save(caller, title):
        start.wait()
        reply = caller("PUT", f"users/{acme.user.id}", user_body(row, job_title=title))
        statuses.append(reply.status_code)

    threads = [threading.Thread(target=save, args=(c, t)) for c, t in zip(callers, "AB")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(statuses) == [200, 409]


def test_simultaneous_logins_all_succeed(app, acme):
    errors = []

    def login():
        try:
            Caller(app, acme.user.email)
        except AssertionError as error:
            errors.append(error)

    threads = [threading.Thread(target=login) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []


def test_changes_are_audited_without_secrets(app, root):
    firm = company(app, root)
    firm.admin.ok("POST", f"users/{firm.user.id}/password-link")
    with app.app_context():
        rows = db.session.scalars(select(AuditLog).where(AuditLog.company_id == firm.id)).all()
        assert {"company.created", "user.added", "company.admin_added", "project.created",
                "user.password_link_created"} <= {row.action for row in rows}
        assert all(row.actor_id for row in rows)
        assert "token" not in str([(row.before, row.after) for row in rows])


def test_database_refuses_links_between_companies(ctx, acme, other):
    with pytest.raises(IntegrityError):
        db.session.execute(text("""
            INSERT INTO project_memberships (id, company_id, project_id, membership_id)
            SELECT gen_random_uuid(), :company, :project, id
            FROM company_memberships WHERE user_id = :user
        """), {"company": acme.id, "project": acme.project["id"], "user": other.user.id})


def test_create_super_admin_command(app):
    runner, email = app.test_cli_runner(), unique("Boss") + "@Example.com"
    args = ["create-super-admin", "--email", email, "--name", "Boss"]
    weak = runner.invoke(args=args, input="short\nshort\n")
    assert weak.exit_code == 1 and "10 characters" in weak.output
    done = runner.invoke(args=args, input="long enough 123\nlong enough 123\n")
    assert done.exit_code == 0, done.output
    assert "long enough" not in done.output
    assert Caller(app, email, "long enough 123").ok("GET", "auth/me")["is_super_admin"]
    assert "already" in runner.invoke(args=args, input="long enough 123\nlong enough 123\n").output


def test_new_admin_link_for_account_without_password(app, root, acme):
    email = unique("p") + "@example.com"
    acme.admin.ok("POST", "users", {"email": email, "full_name": "Pending"})
    second = root.ok("POST", "companies", {"code": unique("S"), "name": "Second"})
    added = root.ok("POST", f"companies/{second['id']}/admins", {"email": email})
    set_password(app, added["password_link"])
    assert len(Caller(app, email).ok("GET", "auth/me")["companies"]) == 2
