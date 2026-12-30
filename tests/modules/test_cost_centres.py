import uuid

import pytest

from app.common.errors import ValidationError
from app.modules.cost_centres import service
from tests.helpers import add_user, company, give_roles, unique


@pytest.fixture(scope="module")
def firm(app, root):
    firm = company(app, root)
    firm.second = root.ok("POST", "projects", {"code": unique("Q"), "name": "Bridge"},
                          company_id=firm.id)
    return firm


@pytest.fixture
def member(app, firm):
    person = add_user(app, firm.admin)
    firm.admin.ok("POST", f"projects/{firm.project['id']}/members", {"user_id": person.id})
    return person


def add(caller, **fields):
    return caller("POST", "cost-centres", {"code": unique("CC"), "name": "Civil"} | fields)


def new(firm, project=None, **fields):
    return firm.admin.ok("POST", "cost-centres", {
        "code": unique("CC"), "name": "Civil", "budget": "5000.00",
        "project_id": project and project["id"]} | fields)


def body(row, **changes):
    return {name: row[name] for name in ("name", "description", "budget", "row_version")} | changes


def ids(caller, query=""):
    return {row["id"] for row in caller.ok("GET", f"cost-centres?page_size=100{query}")}


def test_life(firm):
    row = new(firm, firm.project, code="civ-01", description="Slabs")
    assert (row["code"], row["project_code"]) == ("CIV-01", firm.project["code"])
    path = f"cost-centres/{row['id']}"
    changed = firm.admin.ok("PUT", path, body(row, name="Civil works", budget="7500.50"))
    assert (changed["name"], changed["budget"]) == ("Civil works", "7500.50")
    assert firm.admin("PUT", path, body(row)).json["error"]["code"] == "CONFLICT"
    for fixed in ({"code": "X"}, {"project_id": None}, {"company_id": firm.id}):
        assert firm.admin("PUT", path, body(changed) | fixed).status_code == 422
    assert add(firm.admin, code="Civ-01").json["error"]["code"] == "CODE_IN_USE"
    assert firm.admin.ok("POST", f"{path}/deactivate")["is_active"] is False
    assert firm.admin.ok("POST", f"{path}/activate")["is_active"] is True
    assert ids(firm.admin, "&q=civil+works") == {row["id"]}


@pytest.mark.parametrize("budget", ["-1", "1.005", "NaN", "abc", "1e30"])
def test_wrong_budget(firm, budget):
    assert "budget" in add(firm.admin, budget=budget).json["error"]["fields"]


def test_members_see_what_they_can_use_without_budgets(firm, member):
    mine, theirs, everyone = new(firm, firm.project), new(firm, firm.second), new(firm)
    closed = new(firm, firm.project)
    firm.admin.ok("POST", f"cost-centres/{closed['id']}/deactivate")
    seen = ids(member)
    assert {mine["id"], everyone["id"]} <= seen
    assert seen.isdisjoint({theirs["id"], closed["id"]})
    assert member.ok("GET", f"cost-centres/{mine['id']}")["budget"] is None
    assert member("GET", f"cost-centres/{theirs['id']}").status_code == 404
    query = f"&project_id={firm.project['id']}"
    assert everyone["id"] not in ids(member, query)
    assert {mine["id"], everyone["id"]} <= ids(member, f"{query}&include_company_wide=true")
    assert add(member).status_code == 403
    assert member("PUT", f"cost-centres/{mine['id']}", body(mine)).status_code == 403


def test_project_role_counts_only_in_its_project(firm, member):
    mine, theirs, everyone = new(firm, firm.project), new(firm, firm.second), new(firm)
    give_roles(firm.admin, member.id, (
        ["cost_centres.view", "cost_centres.create", "cost_centres.edit"], firm.project["id"]))
    assert add(member, project_id=firm.project["id"]).status_code == 201
    assert add(member, project_id=firm.second["id"]).status_code == 403
    assert add(member).status_code == 403  # for the whole company
    assert member.ok("GET", f"cost-centres/{mine['id']}")["budget"] == "5000.00"
    assert member.ok("GET", f"cost-centres/{everyone['id']}")["budget"] is None
    assert member("PUT", f"cost-centres/{mine['id']}", body(mine)).status_code == 200
    assert member("PUT", f"cost-centres/{everyone['id']}", body(everyone)).status_code == 403
    assert member("POST", f"cost-centres/{theirs['id']}/deactivate").status_code == 404


def test_editor_who_cannot_see_the_budget_cannot_erase_it(firm, member):
    row = new(firm, firm.project)
    give_roles(firm.admin, member.id, (["cost_centres.edit"], firm.project["id"]))
    shown = member.ok("GET", f"cost-centres/{row['id']}")
    member.ok("PUT", f"cost-centres/{row['id']}", body(shown, name="New name"))
    after = firm.admin.ok("GET", f"cost-centres/{row['id']}")
    assert (after["name"], after["budget"]) == ("New name", "5000.00")


def test_other_companies(firm, other):
    foreign = other.admin.ok("POST", "cost-centres", {"code": "FOREIGN", "name": "x"})
    assert firm.admin("GET", f"cost-centres/{foreign['id']}").status_code == 404
    assert firm.admin("PUT", f"cost-centres/{foreign['id']}", body(foreign)).status_code == 404
    assert foreign["id"] not in ids(firm.admin)
    assert add(firm.admin, project_id=other.project["id"]).status_code == 422
    assert add(firm.admin, code="FOREIGN").status_code == 201  # codes are per company


def test_what_a_document_may_use(app, firm, other):
    mine, theirs, everyone = new(firm, firm.project), new(firm, firm.second), new(firm)
    closed = new(firm)
    firm.admin.ok("POST", f"cost-centres/{closed['id']}/deactivate")
    project_id = uuid.UUID(firm.project["id"])
    with app.app_context():
        def usable(row, company_id=firm.id):
            try:
                service.require_usable(uuid.UUID(company_id), uuid.UUID(row["id"]), project_id)
                return True
            except ValidationError:
                return False
        assert usable(mine) and usable(everyone)
        assert not usable(theirs) and not usable(closed) and not usable(mine, other.id)
