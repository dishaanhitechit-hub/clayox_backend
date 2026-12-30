"""Which company is this request for, and may the user work in it?"""
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from functools import wraps
from zoneinfo import ZoneInfo

from flask import g, request
from sqlalchemy import select
from sqlalchemy.orm import contains_eager, joinedload

from app.common.errors import AppError, PermissionDenied
from app.core.authentication import authenticate
from app.core.tenant_management import scope
from app.extensions import db
from app.models.company import Company
from app.models.membership import CompanyMembership
from app.models.user import User


class CompanyRequired(AppError):
    code = "COMPANY_REQUIRED"
    message = "Choose a company: send its ID in the X-Company-Id header."


class CompanyAccessDenied(PermissionDenied):
    # The same answer for unknown companies, so IDs cannot be probed.
    code = "COMPANY_ACCESS_DENIED"
    message = "You do not have access to this company."


@dataclass(frozen=True)
class Tenant:
    company: Company
    user: User
    membership: CompanyMembership | None  # None for a Super Admin from outside

    @property
    def is_admin(self) -> bool:
        return self.user.is_super_admin or (
            self.membership is not None and self.membership.is_company_admin
        )


def find_member(company_id, user_id, *, active_only=True) -> CompanyMembership | None:
    statement = select(CompanyMembership).where(
        CompanyMembership.company_id == company_id, CompanyMembership.user_id == user_id
    ).options(joinedload(CompanyMembership.user))
    if active_only:
        statement = statement.join(CompanyMembership.user).where(
            CompanyMembership.is_active, User.is_active
        )
    return db.session.scalar(statement)


def open_tenant(company_id) -> Tenant:
    """The user's context in a company. Refuses companies they do not belong to."""
    company = db.session.get(Company, company_id)
    membership = find_member(company_id, g.user.id)
    allowed = company is not None and (
        g.user.is_super_admin or (membership is not None and company.is_active)
    )
    if not allowed:
        raise CompanyAccessDenied
    scope.set_scope([company.id], g.user.id)
    return Tenant(company, g.user, membership)


def my_tenants() -> dict[uuid.UUID, Tenant]:
    """Every company the signed-in user works in, for lists such as the approval
    inbox. After this, the request may read all of them."""
    memberships = db.session.scalars(
        select(CompanyMembership).join(CompanyMembership.company)
        .options(contains_eager(CompanyMembership.company))
        .where(CompanyMembership.user_id == g.user.id, CompanyMembership.is_active,
               Company.is_active)
    ).all()
    if not g.user.is_super_admin:
        scope.set_scope([row.company_id for row in memberships], g.user.id)
    return {row.company_id: Tenant(row.company, g.user, row) for row in memberships}


def today_in(company: Company) -> date:
    return datetime.now(ZoneInfo(company.timezone)).date()


def select_tenant() -> Tenant:
    authenticate()
    header = request.headers.get("X-Company-Id")
    if header:
        try:
            return open_tenant(uuid.UUID(header))
        except ValueError:
            raise CompanyAccessDenied from None
    # Most people belong to one company, so they need not send the header.
    ids = db.session.scalars(
        select(CompanyMembership.company_id).join(CompanyMembership.company).where(
            CompanyMembership.user_id == g.user.id, CompanyMembership.is_active,
            Company.is_active,
        ).limit(2)
    ).all()
    if len(ids) != 1 or g.user.is_super_admin:
        raise CompanyRequired
    return open_tenant(ids[0])


def require_company(view):
    """Any member of the selected company. The view reads g.tenant."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        g.tenant = select_tenant()
        return view(*args, **kwargs)
    return wrapper


def require_company_admin(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        g.tenant = select_tenant()
        if not g.tenant.is_admin:
            raise PermissionDenied
        return view(*args, **kwargs)
    return wrapper
