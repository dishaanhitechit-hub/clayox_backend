from sqlalchemy import and_, or_, select
from sqlalchemy.orm import joinedload

from app.core.authorization import allowed_project_ids, allows_company_wide
from app.core.tenant_management.context import Tenant
from app.extensions import db
from app.models.cost_centre import CostCentre
from app.models.membership import ProjectMembership
from app.models.project import Project


def visible(tenant: Tenant):
    """With the right to view: everything there. Every member: the active CC codes
    they can use, which are those of their projects and of the whole company."""
    statement = select(CostCentre).where(
        CostCentre.company_id == tenant.company.id).options(joinedload(CostCentre.project))
    if allows_company_wide(tenant, "cost_centres", "view"):
        return statement
    mine = select(ProjectMembership.project_id).where(
        ProjectMembership.membership_id == tenant.membership.id)
    return statement.where(or_(
        CostCentre.project_id.in_(allowed_project_ids(tenant, "cost_centres", "view")),
        and_(CostCentre.is_active,
             or_(CostCentre.project_id.is_(None), CostCentre.project_id.in_(mine))),
    ))


def search(tenant: Tenant, query: dict):
    statement = visible(tenant).order_by(CostCentre.code, CostCentre.id)
    if query["q"]:
        statement = statement.where(or_(
            CostCentre.code.icontains(query["q"], autoescape=True),
            CostCentre.name.icontains(query["q"], autoescape=True),
        ))
    if query["is_active"] is not None:
        statement = statement.where(CostCentre.is_active == query["is_active"])
    if query["project_id"]:
        same = CostCentre.project_id == query["project_id"]
        if query["include_company_wide"]:
            same = or_(same, CostCentre.project_id.is_(None))
        statement = statement.where(same)
    return statement


def by_id(tenant: Tenant, cost_centre_id) -> CostCentre | None:
    return db.session.scalar(visible(tenant).where(CostCentre.id == cost_centre_id))


def by_code(company_id, code: str) -> CostCentre | None:
    return db.session.scalar(select(CostCentre).where(
        CostCentre.company_id == company_id, CostCentre.code == code))


def usable(company_id, cost_centre_id, project_id) -> CostCentre | None:
    return db.session.scalar(select(CostCentre).where(
        CostCentre.company_id == company_id, CostCentre.id == cost_centre_id,
        CostCentre.is_active,
        or_(CostCentre.project_id.is_(None), CostCentre.project_id == project_id)))


def active_project(company_id, project_id) -> Project | None:
    return db.session.scalar(select(Project).where(
        Project.company_id == company_id, Project.id == project_id, Project.is_active))
