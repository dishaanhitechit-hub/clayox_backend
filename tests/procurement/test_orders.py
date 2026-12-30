import pytest

from tests.procurement.conftest import BUYER, SOON, Site, at_once, code, status, version


def put(site, order, *quantities, **fields):
    return site.buyer("PUT", f"purchase-orders/{order['document']['id']}",
                      site.change(order, *quantities, **fields))


def held(site, row):
    return site.get(row)["items"][0]["ordered_quantity"]


def line(row, quantity="10", price="375", **fields):
    return {"requisition_item_id": row["items"][0]["id"], "quantity": quantity,
            "unit_price": price} | fields


def test_life(site):
    row = site.approved()
    order = site.order((row, "80"))
    assert order["document"]["doc_number"].startswith("PO/")
    assert (order["document"]["title"], order["payment_terms"]) == ("Supplier 19", "30 days")
    assert order["document"]["department_id"] == site.department
    assert order["document"]["available_actions"] == ["edit", "submit", "cancel"]
    order = site.do(order, "submit")
    refused = site.buyer("POST", f"purchase-orders/{order['document']['id']}/issue", version(order))
    assert code(refused) == "STATUS_NOT_ALLOWED"
    site.approve(order, site.manager)
    order = site.buyer.ok("GET", f"purchase-orders/{order['document']['id']}")
    assert order["document"]["available_actions"] == ["cancel", "issue"]
    order = site.do(order, "issue")
    assert (status(order), order["issued_revision_no"]) == ("ISSUED", 1)
    assert order["items"][0]["issued_quantity"] == "80.000" and order["issued_at"]
    assert order["document"]["available_actions"] == ["cancel", "revise"]
    listed = site.buyer.ok("GET", f"purchase-orders?requisition_id={row['document']['id']}")
    assert [o["document"]["id"] for o in listed] == [order["document"]["id"]]


@pytest.mark.parametrize("place, gst", [
    (None, ("3037.50", "3037.50", "0.00")),  # the company's own state, 19
    ("27", ("0.00", "0.00", "6075.00")),
])
def test_gst_depends_on_the_states(site, place, gst):
    order = site.order(line(site.approved(), "100", discount="3750") | {"quantity": "80"}
                       | {"unit_price": "468.75"}, place_of_supply=place)
    assert order["taxable"] == "33750.00"
    assert (order["cgst"], order["sgst"], order["igst"]) == gst
    assert order["total"] == order["document"]["amount"] == "39825.00"


def test_half_a_paisa_is_rounded_up_per_line(site):
    order = site.order(line(site.approved(), "1", "0.50", gst_rate="18"))
    assert (order["cgst"], order["sgst"], order["total"]) == ("0.05", "0.05", "0.60")


def test_wrong_input(site):
    row = site.approved()

    def refused(*lines, **fields):
        reply = site.buyer("POST", "purchase-orders/from-requisition",
                           site.order_body(*lines, **fields))
        assert reply.status_code == 422, reply.json
        return set(reply.json["error"]["fields"])

    assert refused(line(row, "0")) == {"items.0.quantity"}
    assert refused(line(row), line(row)) == {"items.1.requisition_item_id"}
    assert refused(line(row, "1", "10", discount="10.01")) == {"items.0.discount"}
    assert refused(line(row), place_of_supply="00") == {"place_of_supply"}
    assert refused(line(row), status="APPROVED") == {"status"}
    assert refused(line(row, total="1")) == {"items.0.total"}
    assert refused() == {"items"}
    nowhere = site.admin.ok("POST", "suppliers", {"code": "NOSTATE", "name": "x"})["id"]
    assert refused(line(row), supplier_id=nowhere) == {"supplier_id"}
    assert held(site, row) == "0.000"


def test_only_from_approved_requisitions(site):
    draft = site.requisition()
    reply = site.buyer("POST", "purchase-orders/from-requisition", site.order_body((draft, "1")))
    assert code(reply) == "REQUISITION_NOT_APPROVED"
    # There is no other way to make one.
    assert site.buyer("POST", "purchase-orders", {}).status_code == 405


def test_one_order_from_two_requisitions(site):
    one, two = site.approved(), site.approved(site.item("5", product=site.sand))
    order = site.order((one, "80"), (two, "2"))
    assert [i["requisition_number"] for i in order["items"]] == [
        one["document"]["doc_number"], two["document"]["doc_number"]]
    assert status(site.get(one)) == "FULLY_CONVERTED"
    assert status(site.get(two)) == "PARTIALLY_CONVERTED"
    # Taking a line out of a draft frees it.
    assert put(site, order, "80").status_code == 200
    assert (status(site.get(two)), held(site, two)) == ("APPROVED", "0.000")


def test_projects_cannot_be_mixed(site, root):
    second = root.ok("POST", "projects", {"code": "OTHER", "name": "Other"}, company_id=site.id)
    from tests.procurement.conftest import APPROVER, ENGINEER
    site.grant(site.engineer, ENGINEER, second)
    for person in (site.manager, site.head):
        site.grant(person, APPROVER, second)
    here = site.approved()
    general = site.admin.ok("POST", "cost-centres", {"code": "GEN", "name": "General"})["id"]
    there = site.engineer.ok("POST", "requisitions", site.body(
        project_id=second["id"], cost_centre_id=general))
    site.engineer.ok("POST", f"requisitions/{there['document']['id']}/submit", version(there))
    site.approve(there, site.manager, site.head)
    # The buyer has no rights in the second project: its lines do not exist for them.
    reply = site.buyer("POST", "purchase-orders/from-requisition", site.order_body((there, "1")))
    assert reply.json["error"]["fields"] == {"items.0.requisition_item_id": ["Not found."]}
    site.grant(site.buyer, BUYER, second)
    reply = site.buyer("POST", "purchase-orders/from-requisition",
                       site.order_body((here, "1"), (there, "1")))
    assert "same project" in reply.json["error"]["fields"]["items"][0]
    order = site.order((here, "1"))
    reply = site.buyer("PUT", f"purchase-orders/{order['document']['id']}",
                       site.change(order, "1") | {"items": [line(here), line(there)]})
    assert "another project" in reply.json["error"]["fields"]["items.1.requisition_item_id"][0]


def test_editing_a_draft_changes_what_it_holds(site):
    row = site.approved()
    order = site.order((row, "50"))
    assert put(site, order, "80").json["data"]["document"]["current_revision"] == 2
    assert status(site.get(row)) == "FULLY_CONVERTED"
    assert code(put(site, order, "80.001")) == "QUANTITY_EXCEEDS_BALANCE"
    assert held(site, row) == "80.000"
    put(site, order, "10")
    assert (status(site.get(row)), held(site, row)) == ("PARTIALLY_CONVERTED", "10.000")
    other = site.order((row, "70"))
    assert other["items"][0]["available_quantity"] == "70.000"


def test_rejected_and_cancelled_orders_free_their_quantity(site):
    row = site.approved()
    order = site.do(site.order((row, "80")), "submit")
    site.decide(site.manager, order, "return")
    assert held(site, row) == "80.000"  # it is only being corrected
    order = site.do(order, "resubmit")
    site.decide(site.manager, order, "reject")
    assert (status(site.get(row)), held(site, row)) == ("APPROVED", "0.000")
    path = f"purchase-orders/{order['document']['id']}"
    rejected = site.buyer.ok("GET", path)
    assert rejected["document"]["available_actions"] == []
    assert code(site.buyer("POST", f"{path}/revise", version(rejected) | {"remarks": "x"})
                ) == "STATUS_NOT_ALLOWED"  # a rejected new order is final
    issued = site.issued((row, "80"))
    site.do(issued, "cancel", remarks="Supplier closed")
    assert (status(site.get(row)), held(site, row)) == ("APPROVED", "0.000")
    traced, = site.buyer.ok("GET", f"procurement/traceability/{row['document']['id']}")
    assert [o["released"] for o in traced["items"][0]["orders"]] == [True, True]


def test_changing_an_issued_order(site):
    row = site.approved()
    order = site.issued((row, "60"))
    order = site.do(order, "revise", remarks="Less is enough")
    assert status(order) == "REVISING"
    assert put(site, order, "40").status_code == 200
    # The supplier still has 60, so 60 stay held.
    assert held(site, row) == "60.000"
    reply = site.buyer("POST", "purchase-orders/from-requisition", site.order_body((row, "21")))
    assert code(reply) == "QUANTITY_EXCEEDS_BALANCE"
    order = site.do(order, "submit")
    site.approve(order, site.manager)
    assert held(site, row) == "60.000"
    order = site.do(order, "issue")
    assert (order["issued_revision_no"], held(site, row)) == (2, "40.000")
    assert status(site.order((row, "40"))) == "DRAFT"
    before = site.buyer.ok("GET", f"documents/{order['document']['id']}/revisions/1")
    assert before["snapshot"]["items"][0]["quantity"] == "60"


def test_rejected_change_keeps_the_issued_order(site):
    row = site.approved()
    order = site.issued((row, "60"))
    site.do(order, "revise", remarks="More")
    assert code(put(site, order, "81")) == "QUANTITY_EXCEEDS_BALANCE"
    put(site, order, "80")
    assert held(site, row) == "80.000"
    order = site.do(order, "submit")
    site.decide(site.manager, order, "reject")
    order = site.buyer.ok("GET", f"purchase-orders/{order['document']['id']}")
    assert (status(order), order["issued_revision_no"]) == ("REJECTED", 1)
    assert held(site, row) == "80.000" and order["items"][0]["issued_quantity"] == "60.000"
    assert "revise" in order["document"]["available_actions"]
    site.do(order, "revise", remarks="Back to the issued quantity")
    put(site, order, "60")
    assert held(site, row) == "60.000"


def test_an_issued_line_is_set_to_zero_not_removed(site):
    one, two = site.approved(), site.approved()
    order = site.issued((one, "10"), (two, "10"))
    site.do(order, "revise", remarks="One line less")
    assert "Set its quantity to 0" in put(site, order, "10").json["error"]["fields"]["items"][0]
    assert put(site, order, "0", "0").status_code == 422
    other = site.new_supplier("27")
    assert "supplier_id" in put(site, order, "10", "0", supplier_id=other).json["error"]["fields"]
    assert put(site, order, "10", "0").status_code == 200
    assert held(site, two) == "10.000"
    site.do(order, "submit")
    site.approve(order, site.manager)
    site.do(order, "issue")
    assert (held(site, two), status(site.get(two))) == ("0.000", "APPROVED")


def test_submit_needs_a_date_and_an_active_supplier(site):
    supplier = site.new_supplier("19")
    order = site.order((site.approved(), "1"), supplier_id=supplier, expected_delivery=None)
    path = f"purchase-orders/{order['document']['id']}"
    assert "expected_delivery" in site.buyer("POST", f"{path}/submit", version(order)
                                             ).json["error"]["fields"]
    order = put(site, order, "1", expected_delivery=SOON).json["data"]
    site.admin.ok("POST", f"suppliers/{supplier}/deactivate")
    assert "supplier_id" in site.buyer("POST", f"{path}/submit", version(order)
                                       ).json["error"]["fields"]


def test_two_buyers_cannot_both_take_the_last_quantity(site):
    body = [site.approved() for _ in range(3)]
    for row in body:
        replies = at_once(*[lambda row=row: site.buyer(
            "POST", "purchase-orders/from-requisition", site.order_body((row, "50")))] * 4)
        assert sorted(reply.status_code for reply in replies) == [201, 409, 409, 409]
        assert held(site, row) == "50.000"


def test_two_buyers_editing_cannot_exceed_the_balance(site):
    for _ in range(4):
        row = site.approved()
        orders = [site.order((row, "10")) for _ in range(3)]
        bodies = [site.change(order, "50") for order in orders]
        replies = at_once(*[lambda order=order, body=body: site.buyer(
            "PUT", f"purchase-orders/{order['document']['id']}", body)
            for order, body in zip(orders, bodies)])
        assert sorted(reply.status_code for reply in replies) == [200, 409, 409]
        assert held(site, row) == "70.000"


def test_orders_over_the_same_requisitions_do_not_block_each_other(site):
    one, two = site.approved(), site.approved()
    replies = at_once(*[lambda pair=pair: site.buyer(
        "POST", "purchase-orders/from-requisition",
        site.order_body(*[(row, "10") for row in pair]))
        for pair in ((one, two), (two, one)) * 3])
    assert [reply.status_code for reply in replies] == [201] * 6
    assert held(site, one) == held(site, two) == "60.000"


def test_rights(site):
    row = site.approved()
    order = site.order((row, "1"))
    path = f"purchase-orders/{order['document']['id']}"
    reader = site.person("Reader", ["purchase_orders.view"])
    assert reader.ok("GET", path)["document"]["available_actions"] == []
    for action in ("submit", "issue", "cancel", "revise"):
        assert reader("POST", f"{path}/{action}", version(order) | (
            {"remarks": "x"} if action in ("cancel", "revise") else {})).status_code == 403
    assert site.engineer("GET", path).status_code == 403
    assert site.engineer("POST", "purchase-orders/from-requisition", site.order_body((row, "1"))
                         ).status_code == 403


def test_a_project_buyer_can_choose_a_supplier(site):
    site.admin.ok("POST", f"suppliers/{site.new_supplier('33')}/deactivate")
    assert site.buyer("GET", "suppliers").status_code == 403
    found = site.buyer.ok("GET", "purchase-orders/suppliers?q=supplier+19")
    assert site.supplier in [row["id"] for row in found]
    assert set(found[0]) == {"id", "code", "name", "gstin", "state_code", "payment_terms"}
    assert site.buyer.ok("GET", "purchase-orders/suppliers?q=supplier+33") == []
    assert site.engineer("GET", "purchase-orders/suppliers").status_code == 403
    for right, answer in (("edit", 200), ("submit", 403)):
        person = site.person(right, ["purchase_orders.view", f"purchase_orders.{right}"])
        assert person("GET", "purchase-orders/suppliers").status_code == answer


def test_company_isolation(site, app, root):
    order = site.order((site.approved(), "1"))
    stranger = Site(app, root)
    path = f"purchase-orders/{order['document']['id']}"
    assert stranger.buyer("GET", path).status_code == 404
    assert stranger.buyer("POST", f"{path}/cancel", version(order) | {"remarks": "x"}
                          ).status_code == 404
    assert stranger.buyer("GET", f"procurement/traceability/{order['document']['id']}"
                          ).status_code == 404
    assert "supplier_id" in stranger.buyer(
        "POST", "purchase-orders/from-requisition",
        stranger.order_body((stranger.approved(), "1"), supplier_id=site.supplier)
        ).json["error"]["fields"]
