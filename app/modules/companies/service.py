from flask import g

from app.common.errors import Conflict, NotFound, PermissionDenied
from app.common.records import assign, check_version, paginate
from app.core import audit_engine
from app.core.tenant_management.context import find_member, open_tenant
from app.extensions import db
from app.models.company import Company
from app.models.membership import CompanyMembership
from app.modules.companies import repository
from app.modules.users import service as users

DETAILS = ("name", "gstin", "pan", "address", "email", "phone")
SETTINGS = ("currency", "timezone", "financial_year_start_month", "document_number_format")


def list_companies(query: dict) -> dict:
    return paginate(repository.companies(g.user, query), query)


def get_company(company_id) -> Company:
    return open_tenant(company_id).company


def create_company(data: dict) -> Company:
    if repository.by_code(data["code"]):
        raise Conflict("This company code is already used.", code="CODE_IN_USE")
    company = Company(**data)
    db.session.add(company)
    db.session.flush()
    _audit("company.created", company, None, ("code", *DETAILS))
    db.session.commit()
    return company


def update_company(company_id, data: dict) -> Company:
    return _update(get_company(company_id), data, DETAILS, "company.updated")


def set_active(company_id, active: bool) -> Company:
    company = get_company(company_id)
    if company.is_active != active:
        company.is_active = active
        audit_engine.record("company.activated" if active else "company.deactivated",
                            "company", company.id, company_id=company.id)
        db.session.commit()
    return company


def get_settings(company_id) -> Company:
    return get_company(company_id)


def update_settings(company_id, data: dict) -> Company:
    tenant = open_tenant(company_id)
    if not tenant.is_admin:
        raise PermissionDenied
    names = [name for name in SETTINGS if name in data]
    return _update(tenant.company, data, names, "company.settings_updated")


def list_admins(company_id) -> list[CompanyMembership]:
    return repository.admins(get_company(company_id).id)


def add_admin(company_id, data: dict) -> dict:
    """Make someone Company Admin, adding them to the company if needed."""
    tenant = open_tenant(company_id)
    member = users.find_by_email(tenant, data["email"])
    if member is None:
        result = users.add_member(tenant, data, as_admin=True)
    else:
        if not member.is_active:
            raise Conflict("This user is not active in the company.", code="USER_NOT_ACTIVE")
        member.is_company_admin = True
        result = {"user": member, "password_link": None}
    audit_engine.record("company.admin_added", "user", result["user"].user_id,
                        company_id=company_id)
    db.session.commit()
    return result


def remove_admin(company_id, user_id) -> None:
    """They stay in the company as a normal user."""
    member = find_member(company_id, user_id, active_only=False)
    if member is None or not member.is_company_admin:
        raise NotFound
    member.is_company_admin = False
    audit_engine.record("company.admin_removed", "user", user_id, company_id=company_id)
    db.session.commit()


def _update(company: Company, data: dict, names, action: str) -> Company:
    check_version(company, data["row_version"])
    before = audit_engine.snapshot(company, names)
    assign(company, data, names)
    _audit(action, company, before, names)
    db.session.commit()
    return company


def _audit(action, company, before, names) -> None:
    audit_engine.record(action, "company", company.id, company_id=company.id,
                        before=before, after=audit_engine.snapshot(company, names))
