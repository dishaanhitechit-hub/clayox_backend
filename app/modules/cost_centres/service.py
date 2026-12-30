from flask import g

from app.common.errors import Conflict, NotFound, PermissionDenied, ValidationError
from app.common.records import assign, check_version, paginate
from app.core import audit_engine
from app.core.authorization import allows
from app.core.tenant_management.context import Tenant
from app.extensions import db
from app.models.cost_centre import CostCentre
from app.modules.cost_centres import repository

DETAILS = ("name", "description", "budget")


def list_cost_centres(tenant: Tenant, query: dict) -> dict:
    return paginate(repository.search(tenant, query), query)


def get_cost_centre(tenant: Tenant, cost_centre_id) -> CostCentre:
    row = repository.by_id(tenant, cost_centre_id)
    if row is None:
        raise NotFound
    return row


def require_usable(company_id, cost_centre_id, project_id) -> CostCentre:
    """For documents: an active CC code of this very project, or of the whole company."""
    row = repository.usable(company_id, cost_centre_id, project_id)
    if row is None:
        raise ValidationError(fields={
            "cost_centre_id": ["Not an active CC code for this project."]})
    return row


def create_cost_centre(tenant: Tenant, data: dict) -> CostCentre:
    project_id = data["project_id"]
    if project_id and not repository.active_project(tenant.company.id, project_id):
        raise ValidationError(fields={"project_id": ["Not an active project."]})
    # Without a project it is for the whole company, which needs a company-wide role.
    _check(tenant, "create", project_id)
    if repository.by_code(tenant.company.id, data["code"]):
        raise Conflict("This CC code is already used.", code="CODE_IN_USE")
    row = CostCentre(company_id=tenant.company.id, **data)
    db.session.add(row)
    db.session.flush()
    _audit("cost_centre.created", row, after=("code", "project_id", *DETAILS))
    db.session.commit()
    return row


def update_cost_centre(tenant: Tenant, cost_centre_id, data: dict) -> CostCentre:
    """The code and project cannot change: past documents were booked to them."""
    row = _editable(tenant, cost_centre_id)
    check_version(row, data["row_version"])
    before = audit_engine.snapshot(row, DETAILS)
    if not allows(tenant, "cost_centres", "view", row.project_id):
        data = data | {"budget": row.budget}  # they were not shown it, so it stays
    assign(row, data, DETAILS)
    _audit("cost_centre.updated", row, before, DETAILS)
    db.session.commit()
    return row


def set_active(tenant: Tenant, cost_centre_id, active: bool) -> CostCentre:
    row = _editable(tenant, cost_centre_id)
    if row.is_active != active:
        row.is_active = active
        _audit("cost_centre.activated" if active else "cost_centre.deactivated", row)
        db.session.commit()
    return row


def _editable(tenant: Tenant, cost_centre_id) -> CostCentre:
    row = get_cost_centre(tenant, cost_centre_id)
    _check(tenant, "edit", row.project_id)
    return row


def _check(tenant: Tenant, action: str, project_id) -> None:
    g.project_checked = True
    # 403 and not 404: every member may see the CC codes they can use.
    if not allows(tenant, "cost_centres", action, project_id):
        raise PermissionDenied


def _audit(action, row, before=None, after=()) -> None:
    audit_engine.record(action, "cost_centre", row.id, company_id=row.company_id, before=before,
                        after=audit_engine.snapshot(row, after) if after else None)
