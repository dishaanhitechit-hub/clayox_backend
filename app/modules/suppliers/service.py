from app.common.errors import Conflict, NotFound, ValidationError
from app.common.records import assign, check_version, paginate
from app.core import audit_engine
from app.core.tenant_management.context import Tenant
from app.extensions import db
from app.models.supplier import Supplier
from app.modules.suppliers import repository
from app.utils.encryption import decrypt, encrypt

DETAILS = ("name", "gstin", "pan", "state_code", "address", "contact_person", "email", "phone",
           "payment_terms")
BANK = {"account_holder": "bank_account_holder", "bank_name": "bank_name",
        "branch": "bank_branch", "ifsc": "bank_ifsc"}


def list_suppliers(tenant: Tenant, query: dict) -> dict:
    return paginate(repository.search(tenant.company.id, query), query)


def get_supplier(tenant: Tenant, supplier_id) -> Supplier:
    supplier = repository.by_id(tenant.company.id, supplier_id)
    if supplier is None:
        raise NotFound
    return supplier


def require_active(company_id, supplier_id) -> Supplier:
    """For documents: a supplier that can still receive orders."""
    supplier = repository.by_id(company_id, supplier_id)
    if supplier is None or not supplier.is_active:
        raise ValidationError(fields={"supplier_id": ["Not an active supplier."]})
    return supplier


def create_supplier(tenant: Tenant, data: dict) -> Supplier:
    if repository.by_value(tenant.company.id, "code", data["code"]):
        raise Conflict("This supplier code is already used.", code="CODE_IN_USE")
    _check_gstin(tenant, data["gstin"])
    supplier = Supplier(company_id=tenant.company.id, **data)
    db.session.add(supplier)
    db.session.flush()
    _audit("supplier.created", supplier, after=("code", *DETAILS))
    db.session.commit()
    return supplier


def update_supplier(tenant: Tenant, supplier_id, data: dict) -> Supplier:
    supplier = get_supplier(tenant, supplier_id)
    check_version(supplier, data["row_version"])
    _check_gstin(tenant, data["gstin"], supplier.id)
    before = audit_engine.snapshot(supplier, DETAILS)
    assign(supplier, data, DETAILS)
    _audit("supplier.updated", supplier, before, DETAILS)
    db.session.commit()
    return supplier


def set_active(tenant: Tenant, supplier_id, active: bool) -> Supplier:
    supplier = get_supplier(tenant, supplier_id)
    if supplier.is_active != active:
        supplier.is_active = active
        _audit("supplier.activated" if active else "supplier.deactivated", supplier)
        db.session.commit()
    return supplier


# ---- bank details: changing them is a common fraud, so everything is recorded

def get_bank_details(tenant: Tenant, supplier_id) -> dict:
    supplier = get_supplier(tenant, supplier_id)
    if supplier.bank_account_encrypted is None:
        raise NotFound("No bank details were saved for this supplier.", code="NO_BANK_DETAILS")
    details = _bank(supplier)
    audit_engine.record("supplier.bank_details_viewed", "supplier", supplier.id,
                        company_id=supplier.company_id)
    db.session.commit()
    return details


def set_bank_details(tenant: Tenant, supplier_id, data: dict) -> dict:
    supplier = get_supplier(tenant, supplier_id)
    check_version(supplier, data["row_version"])
    before = _bank(supplier) if supplier.bank_account_encrypted else {}
    changed = [name for name in (*BANK, "account_number") if data[name] != before.get(name)]
    if changed:
        ending = supplier.bank_account_last4
        for name, column in BANK.items():
            setattr(supplier, column, data[name])
        supplier.bank_account_encrypted = encrypt(data["account_number"])
        supplier.bank_account_last4 = data["account_number"][-4:]
        # The audit log says what changed, never the full number.
        audit_engine.record(
            "supplier.bank_details_changed", "supplier", supplier.id,
            company_id=supplier.company_id, before={"ending": ending} if ending else None,
            after={"ending": supplier.bank_account_last4, "changed": changed})
        db.session.commit()
    return _bank(supplier)


def _bank(supplier: Supplier) -> dict:
    return {name: getattr(supplier, column) for name, column in BANK.items()} | {
        "account_number": decrypt(supplier.bank_account_encrypted),
        "row_version": supplier.row_version}


# ---- internal

def _check_gstin(tenant: Tenant, gstin: str | None, own_id=None) -> None:
    """The same firm twice, under two codes, would hide what is bought from it."""
    other = gstin and repository.by_value(tenant.company.id, "gstin", gstin)
    if other and other.id != own_id:
        raise Conflict(f"This GSTIN already belongs to supplier {other.code}.",
                       code="GSTIN_IN_USE")


def _audit(action, row, before=None, after=()) -> None:
    audit_engine.record(action, "supplier", row.id, company_id=row.company_id, before=before,
                        after=audit_engine.snapshot(row, after) if after else None)
