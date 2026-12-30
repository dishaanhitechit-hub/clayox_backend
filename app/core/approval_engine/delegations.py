"""Cover while someone is away. It applies to approvals that start in that time;
a task someone already has is passed on with its own Delegate button."""
from datetime import UTC, datetime

from app.common.errors import Conflict, NotFound, PermissionDenied, ValidationError
from app.common.records import paginate
from app.core import audit_engine
from app.core.approval_engine import repository
from app.core.authorization import allows
from app.core.document_engine import registry
from app.core.tenant_management.context import Tenant, find_member, today_in
from app.extensions import db
from app.models.approval_delegation import ApprovalDelegation

AUDITED = ("delegator_id", "delegate_id", "doc_type", "project_id", "starts_on", "ends_on",
           "reason")


def list_delegations(tenant: Tenant, query: dict) -> dict:
    """My own, given and received. People who can see approvals may ask for all."""
    if query["everyone"] and not allows(tenant, "approvals", "view", None):
        raise PermissionDenied
    query = query | {"in_force_on": today_in(tenant.company) if query["current"] else None}
    user_id = None if query["everyone"] else tenant.user.id
    return paginate(repository.delegations(tenant.company.id, user_id, query), query)


def create_delegation(tenant: Tenant, data: dict) -> ApprovalDelegation:
    """Only for oneself: nobody can arrange to receive another person's approvals."""
    if tenant.membership is None:
        raise PermissionDenied("Only people of this company can do this.")
    if data["delegate_user_id"] == tenant.user.id:
        raise ValidationError(fields={"delegate_user_id": ["Choose someone else."]})
    delegate = find_member(tenant.company.id, data["delegate_user_id"])
    if delegate is None:
        raise ValidationError(fields={"delegate_user_id": ["Not an active user."]})
    if data["doc_type"] and registry.find(data["doc_type"]) is None:
        raise ValidationError(fields={"doc_type": ["Unknown document type."]})
    if data["project_id"] and not repository.project(tenant.company.id, data["project_id"]):
        raise ValidationError(fields={"project_id": ["Not found."]})
    if data["ends_on"] < today_in(tenant.company):
        raise ValidationError(fields={"ends_on": ["This date is in the past."]})
    repository.lock_member(tenant.membership.id)  # two at once must not overlap
    row = ApprovalDelegation(
        company_id=tenant.company.id, delegator_id=tenant.user.id, delegate_id=delegate.user_id,
        **{name: data[name] for name in ("doc_type", "project_id", "starts_on", "ends_on",
                                         "reason")},
    )
    if repository.overlapping_delegation(row):
        raise Conflict("You already have a delegation for these dates.",
                       code="DELEGATION_OVERLAP")
    db.session.add(row)
    db.session.flush()
    _audit("approval_delegation.created", row)
    db.session.commit()
    return row


def end_delegation(tenant: Tenant, delegation_id) -> None:
    """Tasks the colleague already has stay with them."""
    row = repository.delegation(tenant.company.id, delegation_id)
    may_manage = allows(tenant, "approvals", "configure", None)
    if row is None or (tenant.user.id not in (row.delegator_id, row.delegate_id)
                       and not may_manage):
        raise NotFound
    if row.delegator_id != tenant.user.id and not may_manage:
        raise PermissionDenied("Only the person who is away can end this.")
    if row.ended_at is None:
        row.ended_at, row.ended_by_id = datetime.now(UTC), tenant.user.id
        _audit("approval_delegation.ended", row)
        db.session.commit()


def _audit(action, row) -> None:
    audit_engine.record(action, "approval_delegation", row.id, company_id=row.company_id,
                        after=audit_engine.snapshot(row, AUDITED))
