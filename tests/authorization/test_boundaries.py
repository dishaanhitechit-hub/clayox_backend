"""Who must be refused. Runs over every route, so new routes are covered too."""
import re
import uuid

import pytest

from tests.helpers import add_user, company, unique

PUBLIC = {
    "health.live", "health.ready", "api-docs.openapi_json", "api-docs.openapi_swagger_ui",
    "auth.login", "auth.refresh", "auth.logout", "auth.forgot_password",
    "auth.reset_password",
}
SUPER_ADMIN_ONLY = {
    "companies.create_company", "companies.update_company", "companies.activate",
    "companies.deactivate", "companies.list_admins", "companies.add_admin",
    "companies.remove_admin", "projects.create_project", "projects.activate",
    "projects.deactivate", "users.lock", "users.unlock",
}
EVERY_MEMBER = {
    "auth.logout_all", "auth.change_password", "auth.me", "auth.sessions",
    "auth.end_session", "companies.list_companies", "companies.get_company",
    "companies.get_settings", "projects.list_projects", "projects.get_project",
    "departments.list_departments", "departments.get_department",
    "permissions.my_permissions",
    "cost_centres.list_cost_centres", "cost_centres.get_cost_centre",
    "products.list_products", "products.get_product", "products.list_categories",
    "products.list_units", "procurement.dashboard", "procurement.traceability",
    # Answers with an empty list, or 404 for documents the user may not view.
    "documents.list_documents", "documents.get_document", "documents.history",
    "documents.events", "documents.revisions", "documents.revision",
    "documents.attachments", "documents.add_attachment",
    "documents.download_attachment", "documents.remove_attachment", "documents.list_types",
    # Only one's own tasks and delegations; 404 for all others.
    "approvals.inbox", "approvals.task_candidates", "approvals.list_tasks", "approvals.get_task", "approvals.approve",
    "approvals.reject", "approvals.return_document", "approvals.ask", "approvals.reply",
    "approvals.delegate", "approvals.history", "approvals.list_delegations",
    "approvals.create_delegation", "approvals.end_delegation",
}


def routes(app):
    for rule in app.url_map.iter_rules():
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            path = re.sub(r"<uuid:\w+>", str(uuid.uuid4()), rule.rule)
            path = re.sub(r"<int[^>]*>", "1", path)
            yield rule.endpoint, method, path


def test_every_route_needs_sign_in_unless_listed_as_public(app, client):
    unprotected = {endpoint for endpoint, method, path in routes(app)
                   if client.open(path, method=method, json={}).status_code != 401}
    assert unprotected - PUBLIC == set()


def test_normal_user_is_refused_everywhere_else(acme, app):
    for endpoint, method, path in routes(app):
        if endpoint in PUBLIC | EVERY_MEMBER:
            continue
        path = path.removeprefix("/api/")
        if endpoint == "companies.update_settings":
            path = f"companies/{acme.id}/settings"
            body = acme.user.ok("GET", path)
        else:
            body = {}
        assert acme.user(method, path, body).status_code == 403, endpoint


def test_company_admin_cannot_do_super_admin_work(acme, app):
    for endpoint, method, path in routes(app):
        if endpoint in SUPER_ADMIN_ONLY:
            reply = acme.admin(method, path.removeprefix("/api/"), {})
            assert reply.status_code == 403, endpoint


def test_other_company_is_invisible(acme, other):
    admin = acme.admin
    unknown = admin("GET", f"companies/{uuid.uuid4()}")
    foreign = admin("GET", f"companies/{other.id}")
    assert unknown.status_code == foreign.status_code == 403
    assert unknown.json["error"]["message"] == foreign.json["error"]["message"]
    assert admin("GET", "users", company_id=other.id).status_code == 403
    assert admin("GET", "users", company_id="not-an-id").status_code == 403
    for path in (f"users/{other.user.id}", f"projects/{other.project['id']}",
                 f"projects/{other.project['id']}/members"):
        assert admin("GET", path).status_code == 404, path
    assert admin("POST", f"users/{other.user.id}/password-link").status_code == 404
    assert admin("POST", f"projects/{acme.project['id']}/members",
                 {"user_id": other.user.id}).status_code == 422
    assert [c["id"] for c in admin.ok("GET", "companies")] == [acme.id]
    settings = admin.ok("GET", f"companies/{acme.id}/settings")
    assert admin("PUT", f"companies/{other.id}/settings", settings).status_code == 403


def test_company_admin_cannot_take_over_accounts(app, root, acme, other):
    # Cannot pull in an account that already exists.
    pull = acme.admin("POST", "users", {"email": other.user.email, "full_name": "x"})
    assert pull.json["error"]["code"] == "EMAIL_IN_USE"

    # Cannot get a password link for, or rename, an account another company uses.
    shared = add_user(app, acme.admin)
    root.ok("POST", "users", {"email": shared.email, "full_name": "x"}, company_id=other.id)
    link = acme.admin("POST", f"users/{shared.id}/password-link")
    assert link.json["error"]["code"] == "SHARED_ACCOUNT"
    row = acme.admin.ok("GET", f"users/{shared.id}")
    body = {"full_name": "Renamed", "row_version": row["row_version"]}
    assert acme.admin("PUT", f"users/{shared.id}", body).status_code == 403
    # Company details such as the job title are still theirs to change.
    body |= {"full_name": row["full_name"], "job_title": "Engineer"}
    assert acme.admin.ok("PUT", f"users/{shared.id}", body)["job_title"] == "Engineer"


def test_company_admin_cannot_control_another_admin(app, root):
    firm = company(app, root)
    root.ok("POST", f"companies/{firm.id}/admins", {"email": firm.user.email})
    for action in ("password-link", "deactivate"):
        assert firm.admin("POST", f"users/{firm.user.id}/{action}").status_code == 403


def test_nobody_can_lock_themselves_out(root, acme):
    assert acme.admin("POST", f"users/{acme.admin.id}/deactivate").status_code == 403
    me = root.ok("GET", "auth/me")
    assert root("POST", f"users/{me['id']}/lock").status_code == 403


@pytest.mark.parametrize("field", ["is_super_admin", "is_company_admin", "password_hash",
                                   "company_id"])
def test_protected_fields_are_refused(acme, field):
    body = {"email": unique("u") + "@example.com", "full_name": "U", field: True}
    assert acme.admin("POST", "users", body).status_code == 422
