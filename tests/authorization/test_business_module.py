"""How a future business module, such as requisitions, is protected."""
import pytest
from flask import g
from flask_smorest import Blueprint
from sqlalchemy import select

from app.core.authorization import (
    check_project, limit_to_projects, require_permission,
)
from app.extensions import db
from app.models.project import Project
from tests.helpers import Caller, add_user, app_with_module, company, give_roles, unique

ACTIONS = ("view", "create", "approve")


@pytest.fixture(scope="module")
def sample_app(app, owner_engine):
    """'papers' is a made-up document module. One paper per project, same ID."""
    blp = Blueprint("papers", __name__, url_prefix="/api/papers")

    @blp.get("")
    @require_permission("papers", "view")
    def list_papers():
        rows = limit_to_projects(select(Project.id), Project.id, g.tenant, "papers")
        return {"data": [str(row) for row in db.session.scalars(rows)]}

    @blp.get("/<uuid:project_id>")
    @require_permission("papers", "view")
    def get_paper(project_id):
        check_project(g.tenant, "papers", "view", project_id)
        return {"data": "ok"}

    @blp.post("/<uuid:project_id>")
    @require_permission("papers", "create")
    def create_paper(project_id):
        check_project(g.tenant, "papers", "create", project_id)
        return {"data": "ok"}

    @blp.post("/<uuid:project_id>/approve")
    @require_permission("papers", "approve")
    def approve_paper(project_id):
        check_project(g.tenant, "papers", "approve", project_id)
        return {"data": "ok"}

    @blp.get("/careless")
    @require_permission("papers", "view")
    def careless():
        return {"data": "private"}

    with app_with_module(owner_engine, blp, "papers", ACTIONS) as sample:
        yield sample


@pytest.fixture(scope="module")
def world(sample_app, root):
    root = Caller(sample_app, root.email)
    firm = company(sample_app, root)
    firm.root = root
    firm.a = firm.project["id"]
    firm.b, firm.c = (
        root.ok("POST", "projects", {"code": unique("P"), "name": "P"},
                company_id=firm.id)["id"] for _ in range(2))
    firm.engineer = add_user(sample_app, firm.admin)
    for project in (firm.a, firm.b):
        firm.admin.ok("POST", f"projects/{project}/members", {"user_id": firm.engineer.id})
    give_roles(firm.admin, firm.engineer.id,
               (["papers.view", "papers.create"], firm.a), (["papers.view"], firm.b))
    return firm


def test_create_in_project_a_but_only_view_in_project_b(world):
    user = world.engineer
    assert user("POST", f"papers/{world.a}").status_code == 200
    assert user("GET", f"papers/{world.b}").status_code == 200
    assert user("POST", f"papers/{world.b}").status_code == 403
    # Nothing shows that project C exists.
    assert user("GET", f"papers/{world.c}").status_code == 404
    assert user("POST", f"papers/{world.c}").status_code == 404
    assert set(user.ok("GET", "papers")) == {world.a, world.b}


def test_company_wide_role_covers_every_project(sample_app, world):
    manager = add_user(sample_app, world.admin)
    give_roles(world.admin, manager.id, (["papers.view"], None))
    assert set(manager.ok("GET", "papers")) == {world.a, world.b, world.c}
    assert manager("POST", f"papers/{world.a}").status_code == 403


def test_admins_get_no_business_rights_from_their_position(world):
    assert world.admin("GET", "papers").status_code == 403
    assert world.admin("POST", f"papers/{world.a}/approve").status_code == 403
    root = lambda method, path: world.root(method, path, company_id=world.id)  # noqa: E731
    assert root("GET", f"papers/{world.a}").status_code == 200
    assert root("POST", f"papers/{world.a}").status_code == 403
    assert root("POST", f"papers/{world.a}/approve").status_code == 403


def test_route_that_forgets_the_project_check_fails_closed(world):
    reply = world.engineer("GET", "papers/careless")
    assert reply.status_code == 500
    assert "private" not in reply.text
