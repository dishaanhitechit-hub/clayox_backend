from datetime import UTC, datetime

from flask import g

from app.common.errors import Conflict, NotFound, PermissionDenied, ValidationError
from app.common.records import assign, check_version, paginate
from app.core import audit_engine
from app.core.authentication import password_links, sessions
from app.core.tenant_management.context import Tenant, find_member
from app.extensions import db
from app.models.membership import CompanyMembership
from app.models.user import User
from app.modules.departments import service as departments
from app.modules.users import repository

AUDITED = ("department_id", "reports_to_id", "job_title", "is_company_admin", "is_active")
AUDITED_USER = ("email", "full_name", "phone")


def list_users(tenant: Tenant, query: dict) -> dict:
    return paginate(repository.members(tenant.company.id, query), query)


def get_user(tenant: Tenant, user_id) -> CompanyMembership:
    member = find_member(tenant.company.id, user_id, active_only=False)
    if member is None:
        raise NotFound
    return member


def find_by_email(tenant: Tenant, email: str) -> CompanyMembership | None:
    user = repository.by_email(email)
    return user and find_member(tenant.company.id, user.id, active_only=False)


def create_user(tenant: Tenant, data: dict) -> dict:
    result = add_member(tenant, data)
    db.session.commit()
    return result


def add_member(tenant: Tenant, data: dict, *, as_admin=False) -> dict:
    """Add a person to the company, creating their account if needed. No commit."""
    user = repository.by_email(data["email"])
    if find_by_email(tenant, data["email"]):
        raise Conflict("This person is already in the company.", code="ALREADY_MEMBER")
    if user and not tenant.user.is_super_admin:
        # Otherwise a Company Admin could pull in, or first create and later
        # follow, an account that is also used by another company.
        raise Conflict(
            "This email already has an account. Ask a Super Admin to add it.",
            code="EMAIL_IN_USE",
        )
    if user is None:
        if not data["full_name"]:
            raise ValidationError(fields={"full_name": ["This field is required."]})
        user = User(email=data["email"], full_name=data["full_name"], phone=data["phone"])
        db.session.add(user)
        db.session.flush()

    member = CompanyMembership(
        company_id=tenant.company.id, user=user, is_company_admin=as_admin,
        job_title=data.get("job_title"),
    )
    db.session.add(member)
    db.session.flush()
    _place(tenant, member, data)
    link = None
    if user.password_hash is None:
        link = password_links.create(user, password_links.INVITE_LIFETIME)
    audit_engine.record("user.added", "user", user.id, company_id=tenant.company.id,
                        after=_state(member))
    return {"user": member, "password_link": link}


def update_user(tenant: Tenant, user_id, data: dict) -> CompanyMembership:
    member = get_user(tenant, user_id)
    _check_may_edit(tenant, member)
    check_version(member, data["row_version"])
    before = _state(member)
    account = {name: data[name] for name in ("full_name", "phone")}
    if any(getattr(member.user, name) != value for name, value in account.items()):
        _check_controls_account(tenant, member)
        assign(member.user, account, account)
    member.job_title = data["job_title"]
    _place(tenant, member, data)
    # Always a new version, because the name and phone are stored on the account.
    member.updated_at = datetime.now(UTC)
    db.session.flush()
    audit_engine.record("user.updated", "user", user_id, company_id=tenant.company.id,
                        before=before, after=_state(member))
    db.session.commit()
    return member


def set_active(tenant: Tenant, user_id, active: bool) -> CompanyMembership:
    """Access to this company only. The person's other companies are not affected."""
    member = get_user(tenant, user_id)
    if member.user_id == tenant.user.id:
        raise PermissionDenied("You cannot change your own access.")
    if member.is_company_admin and not tenant.user.is_super_admin:
        raise PermissionDenied("Only a Super Admin can change a Company Admin's access.")
    if member.is_active != active:
        member.is_active = active
        audit_engine.record("user.activated" if active else "user.deactivated",
                            "user", user_id, company_id=tenant.company.id)
        db.session.commit()
    return member


def new_password_link(tenant: Tenant, user_id) -> dict:
    member = get_user(tenant, user_id)
    if member.user_id == tenant.user.id:
        raise PermissionDenied("Use change password for your own account.")
    if member.is_company_admin and not tenant.user.is_super_admin:
        raise PermissionDenied("Only a Super Admin can do this for a Company Admin.")
    if not member.user.is_active or not member.is_active:
        raise Conflict("This user is not active.", code="USER_NOT_ACTIVE")
    _check_controls_account(tenant, member)
    link = password_links.create(member.user, password_links.INVITE_LIFETIME)
    audit_engine.record("user.password_link_created", "user", user_id,
                        company_id=tenant.company.id)
    db.session.commit()
    return link


def set_locked(user_id, locked: bool) -> None:
    """Super Admin only: block or restore the whole account."""
    user = db.session.get(User, user_id)
    if user is None:
        raise NotFound
    if user.id == g.user.id:
        raise PermissionDenied("You cannot lock your own account.")
    if user.is_active == locked:
        user.is_active = not locked
        if locked:
            sessions.revoke_all(user.id, "account_locked")
        audit_engine.record("user.locked" if locked else "user.unlocked", "user", user.id)
        db.session.commit()


def _check_may_edit(tenant: Tenant, member: CompanyMembership) -> None:
    """Department and manager decide who approves, so people who only have a
    users.edit role cannot change their own record or an admin's."""
    if not tenant.is_admin and (member.is_company_admin or member.user_id == tenant.user.id):
        raise PermissionDenied("Ask a Company Admin to change this user.")


def _check_controls_account(tenant: Tenant, member: CompanyMembership) -> None:
    """The account is shared by all of a person's companies, so one company's
    admin may change it only when no other company uses it."""
    if tenant.user.is_super_admin:
        return
    if (member.user.is_super_admin
            or repository.belongs_elsewhere(member.user_id, tenant.company.id)):
        raise PermissionDenied(
            "This account is also used outside your company. Ask a Super Admin.",
            code="SHARED_ACCOUNT",
        )


def _place(tenant: Tenant, member: CompanyMembership, data: dict) -> None:
    """Set department and manager, checking both belong to this company."""
    department_id = data.get("department_id")
    if department_id and department_id != member.department_id:
        departments.require_active(tenant.company.id, department_id)
    member.department_id = department_id

    manager_id = data.get("reports_to_user_id")
    manager = None
    if manager_id:
        manager = find_member(tenant.company.id, manager_id, active_only=False)
        unchanged = manager is not None and manager.id == member.reports_to_id
        usable = manager is not None and manager.is_active and manager.user.is_active
        if not (unchanged or usable):
            raise ValidationError(fields={"reports_to_user_id": ["Not found."]})
        _check_no_loop(member, manager)
    member.reports_to = manager


def _check_no_loop(member: CompanyMembership, manager: CompanyMembership) -> None:
    seen = set()
    current = manager
    while current is not None and current.id not in seen:
        if current.id == member.id:
            raise ValidationError(fields={
                "reports_to_user_id": ["This would make the person their own manager."]
            })
        seen.add(current.id)
        current = current.reports_to


def _state(member: CompanyMembership) -> dict:
    return (audit_engine.snapshot(member.user, AUDITED_USER)
            | audit_engine.snapshot(member, AUDITED))
