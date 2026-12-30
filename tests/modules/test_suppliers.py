import uuid

import pytest
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select, text

from app.common.errors import ValidationError
from app.extensions import db
from app.models.audit_log import AuditLog
from app.modules.suppliers import service
from app.utils.encryption import decrypt, encrypt
from tests.helpers import add_user, company, give_roles, unique

ACCOUNT = "004512345678"
BANK = {"account_holder": "Ambuja Traders", "bank_name": "SBI", "branch": "Kolkata",
        "ifsc": "SBIN0001234", "account_number": ACCOUNT}


@pytest.fixture(scope="module")
def firm(app, root):
    firm = company(app, root)
    firm.buyer = add_user(app, firm.admin)
    give_roles(firm.admin, firm.buyer.id, (
        ["suppliers.view", "suppliers.create", "suppliers.edit"], None))
    return firm


def gstin():
    """A new, well-formed number for West Bengal (19)."""
    return f"19ABCDE{uuid.uuid4().int % 10000:04d}F1Z5"


def new(caller, **fields):
    return caller.ok("POST", "suppliers", {"code": unique("S"), "name": "Ambuja"} | fields)


def edited(row, **changes):
    names = ("name", "gstin", "pan", "state_code", "address", "contact_person", "email", "phone",
             "payment_terms", "row_version")
    return {name: row[name] for name in names} | changes


def with_bank(firm):
    row = new(firm.buyer)
    firm.admin.ok("PUT", f"suppliers/{row['id']}/bank-details",
                  BANK | {"row_version": row["row_version"]})
    return firm.buyer.ok("GET", f"suppliers/{row['id']}")


def test_life(firm):
    number = gstin()
    row = new(firm.buyer, code="amb", gstin=number.lower(), email="Sales@Ambuja.example",
              payment_terms="30 days")
    # State and PAN are read from the GSTIN.
    assert (row["code"], row["gstin"], row["state_code"], row["pan"]) == (
        "AMB", number, "19", number[2:12])
    assert row["email"] == "sales@ambuja.example" and row["bank_account_masked"] is None
    path = f"suppliers/{row['id']}"
    changed = firm.buyer.ok("PUT", path, edited(row, name="Ambuja Cement"))
    assert firm.buyer("PUT", path, edited(row)).json["error"]["code"] == "CONFLICT"
    assert firm.buyer("PUT", path, edited(changed, code="X")).status_code == 422
    for field, value, code in (("code", "AMB", "CODE_IN_USE"),
                               ("gstin", number, "GSTIN_IN_USE")):
        again = firm.buyer("POST", "suppliers", {"code": unique("S"), "name": "x", field: value})
        assert again.json["error"]["code"] == code
    assert firm.buyer.ok("POST", f"{path}/deactivate")["is_active"] is False
    found = firm.buyer.ok("GET", f"suppliers?q={number}&is_active=false")
    assert [s["id"] for s in found] == [row["id"]]


@pytest.mark.parametrize("fields, wrong", [
    ({"gstin": "19ABCDE1234F1X5"}, "gstin"), ({"pan": "ABC"}, "pan"),
    ({"gstin": "19ABCDE1234F1Z5", "pan": "ZZZZZ1234F"}, "pan"),
    ({"gstin": "19ABCDE1234F1Z5", "state_code": "27"}, "state_code"),
    ({"state_code": "00"}, "state_code"), ({"state_code": "39"}, "state_code"),
    ({"email": "x"}, "email"), ({"bank_account_masked": "x"}, "bank_account_masked"),
])
def test_wrong_values(firm, fields, wrong):
    reply = firm.buyer("POST", "suppliers", {"code": unique("S"), "name": "x"} | fields)
    assert reply.status_code == 422 and wrong in reply.json["error"]["fields"]


def test_who_may_do_what(app, firm):
    row = new(firm.buyer)
    assert firm.user("GET", "suppliers").status_code == 403
    assert firm.user("GET", f"suppliers/{row['id']}").status_code == 403
    viewer = add_user(app, firm.admin)
    give_roles(firm.admin, viewer.id, (["suppliers.view"], None))
    assert viewer.ok("GET", f"suppliers/{row['id']}")["id"] == row["id"]
    assert viewer("PUT", f"suppliers/{row['id']}", edited(row)).status_code == 403


def test_bank_details_need_their_own_right(firm):
    row = with_bank(firm)
    path = f"suppliers/{row['id']}/bank-details"
    assert row["bank_account_masked"] == "****5678"
    assert firm.buyer("GET", path).status_code == 403
    assert firm.buyer("PUT", path, BANK | {"row_version": row["row_version"]}).status_code == 403
    for reply in (firm.buyer("GET", f"suppliers/{row['id']}"), firm.buyer("GET", "suppliers"),
                  firm.buyer("PUT", f"suppliers/{row['id']}", edited(row))):
        assert ACCOUNT not in reply.text and "SBIN0001234" not in reply.text
    shown = firm.admin.ok("GET", path)
    assert {name: shown[name] for name in BANK} == BANK


def test_account_number_is_encrypted_and_never_in_the_audit_log(app, firm):
    row = with_bank(firm)
    path = f"suppliers/{row['id']}/bank-details"
    version = firm.admin.ok("GET", path)["row_version"]
    new_account = BANK | {"account_number": "998877665544", "row_version": version}
    changed = firm.admin.ok("PUT", path, new_account)
    # Saving the same details again is not a change.
    firm.admin.ok("PUT", path, new_account | {"row_version": changed["row_version"]})
    with app.app_context():
        stored = db.session.execute(text("SELECT s::text FROM suppliers s WHERE id = :id"),
                                    {"id": row["id"]}).scalar_one()
        assert "998877665544" not in stored
        entries = db.session.scalars(select(AuditLog).where(
            AuditLog.entity_id == row["id"]).order_by(AuditLog.id)).all()
        assert [e.action for e in entries] == [
            "supplier.created", "supplier.bank_details_changed", "supplier.bank_details_viewed",
            "supplier.bank_details_changed"]
        assert entries[-1].before == {"ending": "5678"}
        assert entries[-1].after == {"ending": "5544", "changed": ["account_number"]}
        assert entries[-1].actor_id == uuid.UUID(firm.admin.id)
        assert not any(ACCOUNT in str(e.before) + str(e.after) for e in entries)


@pytest.mark.parametrize("field, value", [
    ("account_number", "12345678"), ("account_number", "1234 5678 9012"), ("ifsc", "SBI1234"),
    ("account_holder", ""), ("ifsc", None)])
def test_wrong_bank_details(firm, field, value):
    row = new(firm.buyer)
    path = f"suppliers/{row['id']}/bank-details"
    reply = firm.admin("PUT", path, BANK | {"row_version": row["row_version"], field: value})
    assert reply.status_code == 422 and field in reply.json["error"]["fields"]
    assert firm.admin("GET", path).json["error"]["code"] == "NO_BANK_DETAILS"
    old = firm.admin("PUT", path, BANK | {"row_version": 99})
    assert old.json["error"]["code"] == "CONFLICT"


def test_other_companies(firm, other):
    row = with_bank(firm)
    version = {"row_version": row["row_version"]}
    for method, path, sent in (("GET", "", None), ("PUT", "", edited(row)),
                               ("POST", "/deactivate", None), ("GET", "/bank-details", None),
                               ("PUT", "/bank-details", BANK | version)):
        assert other.admin(method, f"suppliers/{row['id']}{path}", sent).status_code == 404
    number = gstin()
    new(firm.buyer, gstin=number)
    assert new(other.admin, gstin=number)["gstin"] == number  # unique per company


def test_what_a_document_may_use(app, firm, other):
    good, closed = new(firm.buyer), new(firm.buyer)
    firm.buyer.ok("POST", f"suppliers/{closed['id']}/deactivate")
    with app.app_context():
        assert service.require_active(uuid.UUID(firm.id), uuid.UUID(good["id"]))
        for company_id, row in ((firm.id, closed), (other.id, good)):
            with pytest.raises(ValidationError):
                service.require_active(uuid.UUID(company_id), uuid.UUID(row["id"]))


def test_the_encryption_key_can_be_changed(app):
    old, fresh = (Fernet.generate_key().decode() for _ in range(2))
    before = app.config["ENCRYPTION_KEYS"]
    try:
        with app.app_context():
            app.config["ENCRYPTION_KEYS"] = [old]
            stored = encrypt(ACCOUNT)
            app.config["ENCRYPTION_KEYS"] = [fresh, old]
            assert decrypt(stored) == ACCOUNT
            app.config["ENCRYPTION_KEYS"] = [fresh]
            with pytest.raises(InvalidToken):
                decrypt(stored)
    finally:
        app.config["ENCRYPTION_KEYS"] = before
