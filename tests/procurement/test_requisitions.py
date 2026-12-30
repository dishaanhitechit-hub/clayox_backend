import re
from datetime import date, timedelta

import pytest

from tests.procurement.conftest import (
    APPROVER, ENGINEER, Site, at_once, code, status, version,
)


def put(site, row, body, caller=None):
    return (caller or site.engineer)("PUT", f"requisitions/{row['document']['id']}",
                                     body | version(row))


def test_the_example_from_the_design(site):
    """ARCHITECTURE.md section 11, all 12 steps."""
    site_get = site.get
    row = site.requisition()  # 1
    assert (row["total"], status(row), row["document"]["current_revision"]) == (
        "35872.00", "DRAFT", 1)
    assert re.fullmatch(rf"REQ/{site.project['code']}/\d\d-\d\d/\d{{4}}",
                        row["document"]["doc_number"])
    path = f"requisitions/{row['document']['id']}"
    line = row["items"][0]["id"]
    row = put(site, row, site.body(site.item("100", id=line))).json["data"]  # 2
    assert (row["total"], row["document"]["current_revision"]) == ("44840.00", 2)
    row = site.engineer.ok("POST", f"{path}/submit", version(row))  # 3
    assert status(row) == "PENDING_APPROVAL"
    site.approve(row, site.manager)  # 4
    assert status(site_get(row)) == "PARTIALLY_APPROVED"
    site.decide(site.head, row, "return", "Reduce to 90")  # 5
    row = site_get(row)
    assert status(row) == "RETURNED" and "resubmit" in row["document"]["available_actions"]
    row = put(site, row, site.body(site.item("90", id=line))).json["data"]  # 6
    assert (row["total"], row["document"]["current_revision"]) == ("40356.00", 3)
    row = site.engineer.ok("POST", f"{path}/resubmit", version(row))  # 7
    site.approve(row, site.manager)  # 8
    site.approve(row, site.head)  # 9
    row = site_get(row)
    assert status(row) == "APPROVED"
    first = site.order((row, "60"))  # 10
    assert status(site_get(row)) == "PARTIALLY_CONVERTED"
    refused = site.buyer("POST", "purchase-orders/from-requisition",  # 11
                         site.order_body((row, "40")))
    assert refused.status_code == 409 and code(refused) == "QUANTITY_EXCEEDS_BALANCE"
    assert refused.json["error"]["fields"] == {
        "items.0.quantity": ["Only 30 BAG can be ordered."]}
    second = site.order((row, "30"))  # 12
    row = site_get(row)
    assert status(row) == "FULLY_CONVERTED" and row["items"][0]["balance"] == "0.000"

    history = site.engineer.ok("GET", f"documents/{row['document']['id']}/history?page_size=100")
    assert [event["event_type"] for event in history] == [
        "DOCUMENT_CREATED", "DRAFT_SAVED", "DOCUMENT_REVISION_CREATED",
        "DOCUMENT_SUBMITTED", "APPROVAL_STARTED", "APPROVAL_ASSIGNED",
        "DOCUMENT_APPROVED", "APPROVAL_ASSIGNED", "DOCUMENT_RETURNED",
        "DOCUMENT_UPDATED", "DOCUMENT_REVISION_CREATED",
        "DOCUMENT_RESUBMITTED", "APPROVAL_STARTED", "APPROVAL_ASSIGNED",
        "DOCUMENT_APPROVED", "APPROVAL_ASSIGNED", "DOCUMENT_APPROVED",
        "DOCUMENT_CONVERTED", "DOCUMENT_CONVERTED"]
    assert history[-1]["details"]["purchase_order"] == second["document"]["doc_number"]
    revision = site.engineer.ok("GET", f"documents/{row['document']['id']}/revisions/2")
    assert {"path": "items[1].quantity", "before": "80", "after": "100"} in revision["changes"]

    traced, = site.buyer.ok("GET", f"procurement/traceability/{row['document']['id']}")
    orders = traced["items"][0]["orders"]
    assert [(o["document"]["id"], o["held_quantity"]) for o in orders] == [
        (first["document"]["id"], "60.000"), (second["document"]["id"], "30.000")]
    back, = site.buyer.ok("GET", f"procurement/traceability/{second['document']['id']}")
    assert back["document"]["id"] == row["document"]["id"]
    # The engineer may not see orders, so only the quantities are shown.
    traced, = site.engineer.ok("GET", f"procurement/traceability/{row['document']['id']}")
    assert [o["document"] for o in traced["items"][0]["orders"]] == [None, None]


def test_amounts_are_calculated_and_rounded_by_the_server(site):
    row = site.requisition(site.item("0.333", "99.99"), site.item("3", "10.05", site.sand),
                           site.item("1", "10", tax_rate="0"))
    assert [(i["subtotal"], i["tax_rate"], i["tax_amount"], i["total"]) for i in row["items"]] == [
        ("33.30", "18.00", "5.99", "39.29"), ("30.15", "5.00", "1.51", "31.66"),
        ("10.00", "0.00", "0.00", "10.00")]
    assert (row["subtotal"], row["tax_amount"], row["total"]) == ("73.45", "7.50", "80.95")
    assert row["document"]["amount"] == "80.95"


@pytest.mark.parametrize("change, field", [
    ({"total": "1"}, "total"), ({"status": "APPROVED"}, "status"),
    ({"items": [{"quantity": "0"}]}, "items.0.quantity"),
    ({"items": [{"quantity": "-1"}]}, "items.0.quantity"),
    ({"items": [{"quantity": "1.0005"}]}, "items.0.quantity"),
    ({"items": [{"est_unit_price": "1.005"}]}, "items.0.est_unit_price"),
    ({"items": [{"total": "1"}]}, "items.0.total"),
    ({"items": [{"quantity": "1000000000", "est_unit_price": "1000000000"}]},
     "items.0.quantity"),
    ({"items": [{"id": "00000000-0000-4000-8000-000000000000"}]}, "items.0.id"),
    ({"priority": "SOON"}, "priority"),
])
def test_wrong_input(site, change, field):
    if "items" in change:
        change = {"items": [site.item() | change["items"][0]]}
    reply = site.engineer("POST", "requisitions",
                          site.body(project_id=site.project["id"]) | change)
    assert reply.status_code == 422 and field in reply.json["error"]["fields"]


def test_a_draft_may_be_incomplete_but_not_submitted(site):
    row = site.engineer.ok("POST", "requisitions", {"project_id": site.project["id"]})
    path = f"requisitions/{row['document']['id']}"
    refused = site.engineer("POST", f"{path}/submit", version(row))
    assert set(refused.json["error"]["fields"]) == {"items", "required_date", "cost_centre_id"}
    late = put(site, row, site.body(required_date=str(date.today() - timedelta(2)))).json["data"]
    refused = site.engineer("POST", f"{path}/submit", version(late))
    assert set(refused.json["error"]["fields"]) == {"required_date"}
    assert status(site.get(row)) == "DRAFT"


def test_deactivated_product_cannot_be_submitted(site):
    source = site.admin.ok("GET", f"products/{site.cement}")
    product = site.admin.ok("POST", "products", {
        "code": "OLD", "name": "Old", "category_id": source["category_id"],
        "unit_id": source["unit_id"], "gst_rate": "18"})["id"]
    row = site.requisition(site.item(product=product))
    site.admin.ok("POST", f"products/{product}/deactivate")
    refused = site.engineer("POST", f"requisitions/{row['document']['id']}/submit", version(row))
    assert list(refused.json["error"]["fields"]) == ["items.0.product_id"]
    assert "items.0.product_id" in site.engineer("POST", "requisitions", site.body(
        site.item(product=product), project_id=site.project["id"])).json["error"]["fields"]


def test_only_drafts_and_returned_ones_can_be_edited(site):
    row = site.requisition()
    stale = put(site, row, site.body(purpose="Changed"))
    assert stale.status_code == 200
    assert code(put(site, row, site.body(purpose="Again"))) == "CONFLICT"
    row = stale.json["data"]
    row = site.engineer.ok("POST", f"requisitions/{row['document']['id']}/submit", version(row))
    assert code(put(site, row, site.body())) == "DOCUMENT_LOCKED"


def test_cancel(site):
    row = site.requisition()
    path = f"requisitions/{row['document']['id']}/cancel"
    assert site.engineer("POST", path, version(row)).status_code == 422  # no reason
    assert status(site.engineer.ok("POST", path, version(row) | {"remarks": "Twice"})) == "CANCELLED"
    ordered = site.approved()
    order = site.order((ordered, "1"))
    path = f"requisitions/{ordered['document']['id']}/cancel"
    ordered = site.get(ordered)
    assert "cancel" not in ordered["document"]["available_actions"]
    body = {"remarks": "x"}
    assert code(site.engineer("POST", path, version(ordered) | body)) == "ALREADY_ORDERED"
    site.do(order, "cancel", remarks="Not needed")
    ordered = site.get(ordered)
    assert status(ordered) == "APPROVED"
    assert status(site.engineer.ok("POST", path, version(ordered) | body)) == "CANCELLED"
    refused = site.buyer("POST", "purchase-orders/from-requisition", site.order_body((ordered, "1")))
    assert code(refused) == "REQUISITION_NOT_APPROVED"


def test_a_double_tap_creates_one_requisition(site):
    body = site.body(project_id=site.project["id"], purpose="Double tap")

    def send(key, sent=body, caller=site.engineer):
        return caller.http.post("/api/requisitions", json=sent, headers={
            "Authorization": f"Bearer {caller.tokens['access_token']}", "Idempotency-Key": key})

    replies = at_once(*[lambda: send("tap-12345")] * 3)
    assert [reply.status_code for reply in replies] == [201] * 3, replies[0].json
    assert len({reply.json["data"]["document"]["id"] for reply in replies}) == 1
    assert len(site.engineer.ok("GET", "requisitions?q=double+tap")) == 1
    assert code(send("tap-12345", body | {"purpose": "Other"})) == "IDEMPOTENCY_KEY_REUSED"
    assert send("tap-67890").json["data"]["document"]["id"] != (
        replies[0].json["data"]["document"]["id"])
    assert code(send("short")) == "IDEMPOTENCY_KEY_INVALID"
    # A refused request does not use up the key.
    assert send("tap-again", body | {"items": [site.item("0")]}).status_code == 422
    assert send("tap-again").status_code == 201


def test_who_sees_and_changes(site, other, app, root):
    row = site.requisition()
    path = f"requisitions/{row['document']['id']}"
    second = root.ok("POST", "projects", {"code": "SECOND", "name": "Second"}, company_id=site.id)
    elsewhere = site.person("Elsewhere", ENGINEER, second)
    # The Company Admin has no business rights by position.
    for stranger, answer in ((elsewhere, 404), (site.admin, 403), (other.admin, 403)):
        assert stranger("GET", path).status_code == answer
        assert stranger("POST", f"{path}/cancel", version(row) | {"remarks": "x"}
                        ).status_code == answer
    assert elsewhere.ok("GET", "requisitions") == []
    assert elsewhere("POST", "requisitions", site.body(project_id=site.project["id"])
                     ).status_code == 404
    assert site.buyer.ok("GET", path)["document"]["available_actions"] == []
    assert put(site, row, site.body(), site.buyer).status_code == 403
    # A CC code of one project cannot be used in another.
    wrong = elsewhere("POST", "requisitions", site.body(project_id=second["id"]))
    assert "cost_centre_id" in wrong.json["error"]["fields"]
    # A purchase order route does not open a requisition.
    assert site.buyer("GET", f"purchase-orders/{row['document']['id']}").status_code == 404


def test_nothing_from_another_company(site, app, root):
    foreign = Site(app, root)
    for change in ({"department_id": foreign.department}, {"cost_centre_id": foreign.cost_centre},
                   {"items": [site.item(product=foreign.cement)]}):
        reply = site.engineer("POST", "requisitions",
                              site.body(project_id=site.project["id"]) | change)
        assert reply.status_code == 422, change
    theirs = foreign.approved()
    reply = site.buyer("POST", "purchase-orders/from-requisition", site.order_body((theirs, "1")))
    assert reply.status_code == 422


def test_list_filters_and_dashboard(app, root):
    site = Site(app, root)
    draft, ready = site.requisition(purpose="Lift 50%", priority="URGENT"), site.approved()
    listed = site.engineer.ok("GET", "requisitions?q=50%25&priority=URGENT&mine=true")
    assert [r["document"]["id"] for r in listed] == [draft["document"]["id"]]
    listed = site.buyer.ok("GET", "requisitions?convertible=true")
    assert [r["document"]["id"] for r in listed] == [ready["document"]["id"]]
    assert "convert" in site.get(ready, site.buyer)["document"]["available_actions"]
    items = f"requisitions/{ready['document']['id']}/convertible-items"
    assert [i["balance"] for i in site.buyer.ok("GET", items)] == ["80.000"]
    assert site.buyer.ok(
        "GET", f"requisitions/{draft['document']['id']}/convertible-items") == []
    board = site.buyer.ok("GET", "procurement/dashboard")
    assert {row["status"]: row["count"] for row in board["requisitions"]} == {
        "DRAFT": 1, "APPROVED": 1}
    assert (board["requisitions_to_order"], board["orders_to_issue"]) == (1, 0)
    assert site.admin.ok("GET", "procurement/dashboard")["requisitions"] == []


def test_approver_who_writes_cannot_approve(site):
    both = site.person("Both", ENGINEER + APPROVER)
    row = both.ok("POST", "requisitions", site.body(project_id=site.project["id"]))
    both.ok("POST", f"requisitions/{row['document']['id']}/submit", version(row))
    assert both.ok("GET", "approvals/inbox") == []
