"""A company that buys: an engineer, two approvers, a buyer, products and suppliers."""
import threading
from datetime import date, timedelta

import pytest

from tests.helpers import add_user, company, unique

ENGINEER = [f"requisitions.{a}" for a in ("view", "create", "edit", "submit", "cancel")]
APPROVER = [f"{m}.{a}" for m in ("requisitions", "purchase_orders")
            for a in ("view", "approve", "reject", "return")]
BUYER = ["requisitions.view"] + [f"purchase_orders.{a}" for a in (
    "view", "create", "edit", "submit", "cancel", "issue")]
SOON = str(date.today() + timedelta(10))


class Site:
    def __init__(self, app, root):
        self.app, self.root = app, root
        base = company(app, root)
        self.id, self.admin, self.project = base.id, base.admin, base.project
        self.roles = {}
        row = root.ok("GET", f"companies/{self.id}")
        root.ok("PUT", f"companies/{self.id}", {
            "name": row["name"], "gstin": "19AAAAA0000A1Z5", "row_version": row["row_version"]})
        self.engineer = self.person("Esha Engineer", ENGINEER)
        self.manager = self.person("Paul Manager", APPROVER)
        self.head = self.person("Hana Head", APPROVER)
        self.buyer = self.person("Bala Buyer", BUYER)
        self.department = self.admin.ok("POST", "departments", {
            "name": "Civil", "head_user_id": self.head.id})["id"]
        self.cost_centre = self.admin.ok("POST", "cost-centres", {
            "code": "CIV", "name": "Civil", "project_id": self.project["id"]})["id"]
        category = self.admin.ok("POST", "products/categories", {"name": "Material"})["id"]
        unit = self.admin.ok("POST", "products/units", {"code": "BAG", "name": "Bags"})["id"]
        self.cement, self.sand = (self.admin.ok("POST", "products", {
            "code": name, "name": name.title(), "category_id": category, "unit_id": unit,
            "gst_rate": rate})["id"] for name, rate in (("CEMENT", "18"), ("SAND", "5")))
        self.supplier = self.new_supplier("19")
        manager, head = {"type": "USER", "user_id": self.manager.id}, {"type": "DEPARTMENT_HEAD"}
        self.workflow("REQUISITION", manager, head)
        self.workflow("PURCHASE_ORDER", manager)

    def person(self, name, permissions, project=None):
        caller = add_user(self.app, self.admin, full_name=name)
        self.grant(caller, permissions, project)
        return caller

    def grant(self, caller, permissions, project=None):
        project = project or self.project
        self.admin("POST", f"projects/{project['id']}/members", {"user_id": caller.id})
        role = self.admin.ok("POST", "roles", {"name": unique("R"), "permissions": permissions})
        now = self.admin.ok("GET", f"users/{caller.id}/assignments")
        kept = [{"role_id": a["role_id"], "project_id": a["project_id"]}
                for a in now["assignments"]]
        self.admin.ok("PUT", f"users/{caller.id}/assignments", {
            "row_version": now["row_version"],
            "assignments": [*kept, {"role_id": role["id"], "project_id": project["id"]}]})

    def new_supplier(self, state):
        return self.admin.ok("POST", "suppliers", {
            "code": unique("S"), "name": f"Supplier {state}", "state_code": state,
            "payment_terms": "30 days"})["id"]

    def workflow(self, doc_type, *approvers):
        row = self.admin.ok("POST", "approvals/workflows", {
            "name": doc_type, "doc_type": doc_type, "rules": [{
                "min_amount": "0", "max_amount": None,
                "levels": [{"approvers": [approver]} for approver in approvers]}]})
        self.admin.ok("POST", f"approvals/workflows/{row['id']}/activate",
                      {"row_version": row["row_version"]})

    # ---- requisitions

    def body(self, *items, **fields):
        return {"department_id": self.department, "cost_centre_id": self.cost_centre,
                "required_date": SOON, "purpose": "Roof slab",
                "items": list(items or [self.item()])} | fields

    def item(self, quantity="80", price="380", product=None, **fields):
        return {"product_id": product or self.cement, "quantity": quantity,
                "est_unit_price": price} | fields

    def requisition(self, *items, **fields):
        return self.engineer.ok("POST", "requisitions", self.body(
            *items, project_id=self.project["id"], **fields))

    def approve(self, row, *people):
        """Everyone named approves, one after the other."""
        for person in people:
            task = next(t for t in person.ok("GET", "approvals/inbox?page_size=100")
                        if t["document"]["id"] == row["document"]["id"])
            person.ok("POST", f"approvals/tasks/{task['id']}/approve", {
                "revision_no": task["document"]["current_revision"]})

    def decide(self, person, row, action, remarks="Because"):
        task = next(t for t in person.ok("GET", "approvals/inbox?page_size=100")
                    if t["document"]["id"] == row["document"]["id"])
        person.ok("POST", f"approvals/tasks/{task['id']}/{action}", {
            "revision_no": task["document"]["current_revision"], "remarks": remarks})

    def approved(self, *items, **fields):
        row = self.requisition(*items, **fields)
        self.engineer.ok("POST", f"requisitions/{row['document']['id']}/submit", version(row))
        self.approve(row, self.manager, self.head)
        return self.get(row)

    def get(self, row, caller=None):
        return (caller or self.engineer).ok("GET", f"requisitions/{row['document']['id']}")

    # ---- purchase orders

    def order_body(self, *lines, **fields):
        """lines: (requisition row, quantity) or a dict"""
        items = [line if isinstance(line, dict) else {
            "requisition_item_id": line[0]["items"][0]["id"], "quantity": line[1],
            "unit_price": "375"} for line in lines]
        return {"supplier_id": self.supplier, "expected_delivery": SOON, "items": items} | fields

    def order(self, *lines, **fields):
        return self.buyer.ok("POST", "purchase-orders/from-requisition",
                             self.order_body(*lines, **fields))

    def do(self, order, action, caller=None, **fields):
        """An action on the order as it is now."""
        path = f"purchase-orders/{order['document']['id']}"
        caller = caller or self.buyer
        return caller.ok("POST", f"{path}/{action}", version(caller.ok("GET", path)) | fields)

    def issued(self, *lines, **fields):
        order = self.order(*lines, **fields)
        self.do(order, "submit")
        self.approve(order, self.manager)
        return self.do(order, "issue")

    def change(self, order, *quantities, **fields):
        """PUT body for an order with new quantities."""
        now = self.buyer.ok("GET", f"purchase-orders/{order['document']['id']}")
        keep = ("supplier_id", "place_of_supply", "payment_terms", "delivery_terms",
                "expected_delivery", "remarks")
        now["supplier_id"] = now["supplier"]["id"]
        return {name: now[name] for name in keep} | version(now) | {"items": [{
            "requisition_item_id": item["requisition_item_id"], "quantity": quantity,
            "unit_price": item["unit_price"], "discount": item["discount"],
        } for item, quantity in zip(now["items"], quantities)]} | fields


def version(row):
    return {"row_version": row["document"]["row_version"]}


def status(row):
    return row["document"]["status"]


def code(reply):
    return reply.json["error"]["code"]


def at_once(*calls):
    start, replies = threading.Barrier(len(calls)), [None] * len(calls)

    def run(number, call):
        start.wait()
        replies[number] = call()

    threads = [threading.Thread(target=run, args=item) for item in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return replies


@pytest.fixture(scope="module")
def site(app, root):
    return Site(app, root)
