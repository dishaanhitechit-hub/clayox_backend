import uuid

import pytest
from sqlalchemy import select

from app.common.errors import ValidationError
from app.extensions import db
from app.models.audit_log import AuditLog
from app.modules.products import service
from tests.helpers import add_user, company, give_roles, unique


@pytest.fixture(scope="module")
def shop(app, root):
    shop = company(app, root)
    shop.category = shop.admin.ok("POST", "products/categories", {"name": "Cement"})
    shop.unit = shop.admin.ok("POST", "products/units", {"code": "bag", "name": "Bags"})
    return shop


def content(shop, **fields):
    return {"code": unique("P"), "name": "OPC 53", "category_id": shop.category["id"],
            "unit_id": shop.unit["id"], "hsn_code": "252329", "gst_rate": "18"} | fields


def new(shop, **fields):
    return shop.admin.ok("POST", "products", content(shop, **fields))


def edited(row, **changes):
    names = ("name", "category_id", "unit_id", "description", "specifications", "hsn_code",
             "gst_rate", "row_version")
    return {name: row[name] for name in names} | changes


def test_life(app, shop):
    row = new(shop, code="opc-53", specifications="IS 12269")
    assert (row["code"], row["category_name"], row["unit_code"], row["gst_rate"]) == (
        "OPC-53", "Cement", "BAG", "18.00")
    path = f"products/{row['id']}"
    changed = shop.admin.ok("PUT", path, edited(row, gst_rate="28.00"))
    assert changed["gst_rate"] == "28.00"
    assert shop.admin("PUT", path, edited(row)).json["error"]["code"] == "CONFLICT"
    assert shop.admin("PUT", path, edited(changed, code="X")).status_code == 422
    again = shop.admin("POST", "products", content(shop, code="OPC-53"))
    assert again.json["error"]["code"] == "CODE_IN_USE"
    assert shop.admin.ok("POST", f"{path}/deactivate")["is_active"] is False
    assert [p["id"] for p in shop.admin.ok("GET", "products?q=opc-53&is_active=false")] == [row["id"]]
    with app.app_context():
        entries = db.session.execute(select(AuditLog.action, AuditLog.before, AuditLog.after)
                                     .where(AuditLog.entity_id == row["id"])
                                     .order_by(AuditLog.id)).all()
    assert [e.action for e in entries] == [
        "product.created", "product.updated", "product.deactivated"]
    assert (entries[1].before["gst_rate"], entries[1].after["gst_rate"]) == ("18.00", "28.00")


@pytest.mark.parametrize("field, value", [
    ("gst_rate", "101"), ("gst_rate", "-1"), ("gst_rate", "18.125"), ("gst_rate", None),
    ("hsn_code", "123"), ("hsn_code", "12345"), ("hsn_code", "25AB"), ("code", "A B"),
    ("category_id", None), ("unit_id", str(uuid.uuid4())), ("name", " "),
])
def test_wrong_values(shop, field, value):
    reply = shop.admin("POST", "products", content(shop, **{field: value}))
    assert reply.status_code == 422 and field in reply.json["error"]["fields"]


def test_everyone_can_look_but_not_change(app, shop):
    row = new(shop)
    user = shop.user
    assert user.ok("GET", f"products/{row['id']}")["name"] == "OPC 53"
    assert user.ok("GET", "products") and user.ok("GET", "products/units")
    assert user.ok("GET", "products/categories?q=cem")[0]["id"] == shop.category["id"]
    keeper = add_user(app, shop.admin)
    give_roles(shop.admin, keeper.id, (["products.create", "products.edit"], None))
    mine = keeper.ok("POST", "products", content(shop))
    keeper.ok("PUT", f"products/{mine['id']}", edited(mine))
    # The lists behind products are a right of their own.
    assert keeper("POST", "products/units", {"code": "X", "name": "x"}).status_code == 403


def test_categories_and_units(shop):
    admin = shop.admin
    assert admin("POST", "products/categories", {"name": "CEMENT"}
                 ).json["error"]["code"] == "NAME_IN_USE"
    assert admin("POST", "products/units", {"code": "BAG", "name": "x"}
                 ).json["error"]["code"] == "CODE_IN_USE"
    category = admin.ok("POST", "products/categories", {"name": "Steel"})
    unit = admin.ok("POST", "products/units", {"code": "MT", "name": "Tonnes"})
    row = new(shop, category_id=category["id"], unit_id=unit["id"])
    category = admin.ok("PUT", f"products/categories/{category['id']}", {
        "name": "steel", "is_active": False, "row_version": category["row_version"]})
    assert admin("PUT", f"products/categories/{category['id']}", {
        "name": "Cement", "is_active": True, "row_version": category["row_version"]}
        ).json["error"]["code"] == "NAME_IN_USE"
    unit = admin.ok("PUT", f"products/units/{unit['id']}", {
        "name": "Tonnes", "is_active": False, "row_version": unit["row_version"]})
    # Existing products keep them and stay editable, new ones cannot choose them.
    row = admin.ok("PUT", f"products/{row['id']}", edited(row, name="TMT bar"))
    assert row["category_name"] == "steel"
    refused = admin("POST", "products", content(shop, unit_id=unit["id"]))
    assert "unit_id" in refused.json["error"]["fields"]
    assert [u["code"] for u in admin.ok("GET", "products/units?is_active=false")] == ["MT"]


def test_other_companies(shop, other):
    foreign_unit = other.admin.ok("POST", "products/units", {"code": "BAG", "name": "Bags"})
    foreign_category = other.admin.ok("POST", "products/categories", {"name": "Cement"})
    foreign = other.admin.ok("POST", "products", content(
        shop, unit_id=foreign_unit["id"], category_id=foreign_category["id"]))
    for field, row in (("unit_id", foreign_unit), ("category_id", foreign_category)):
        assert shop.admin("POST", "products", content(shop, **{field: row["id"]})
                          ).status_code == 422
    assert shop.admin("GET", f"products/{foreign['id']}").status_code == 404
    assert shop.admin("PUT", f"products/{foreign['id']}", edited(foreign)).status_code == 404
    assert shop.admin("PUT", f"products/units/{foreign_unit['id']}", {
        "name": "x", "is_active": True, "row_version": 1}).status_code == 404
    assert foreign["id"] not in [p["id"] for p in shop.admin.ok("GET", "products?page_size=100")]


def test_what_a_document_may_use(app, shop, other):
    good, closed = new(shop), new(shop)
    shop.admin.ok("POST", f"products/{closed['id']}/deactivate")
    with app.app_context():
        assert service.require_active(uuid.UUID(shop.id), uuid.UUID(good["id"])).code == good["code"]
        for company_id, row in ((shop.id, closed), (other.id, good)):
            with pytest.raises(ValidationError):
                service.require_active(uuid.UUID(company_id), uuid.UUID(row["id"]))
