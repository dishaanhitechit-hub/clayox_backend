from datetime import date

from sqlalchemy import and_, false, func, or_, select, text
from sqlalchemy.orm import contains_eager, joinedload, selectinload

from app.extensions import db
from app.models.approval_delegation import ApprovalDelegation
from app.models.approval_history import ApprovalHistory
from app.models.approval_instance import ApprovalInstance, ApprovalTask
from app.models.approval_workflow import (
    ApprovalLevel, ApprovalLevelAssignee, ApprovalWorkflow, ApprovalWorkflowRule,
)
from app.models.department import Department
from app.models.document import Document
from app.models.membership import CompanyMembership
from app.models.permission import Permission
from app.models.project import Project
from app.models.role import Role, RoleAssignment, role_permissions
from app.models.user import User

OPEN_TASK = ("PENDING", "WAITING_REPLY")
OPEN_INSTANCE = ("PENDING", "CONFIG_ERROR")


# ---- workflows

def workflows(company_id, query: dict):
    statement = select(ApprovalWorkflow).where(
        ApprovalWorkflow.company_id == company_id
    ).order_by(ApprovalWorkflow.name, ApprovalWorkflow.version.desc(), ApprovalWorkflow.id)
    if query["q"]:
        statement = statement.where(ApprovalWorkflow.name.icontains(query["q"], autoescape=True))
    for name in ("doc_type", "status", "project_id"):
        if query[name]:
            statement = statement.where(getattr(ApprovalWorkflow, name) == query[name])
    return statement


def workflow(company_id, workflow_id, *, lock=False) -> ApprovalWorkflow | None:
    approvers = (selectinload(ApprovalWorkflow.rules).selectinload(ApprovalWorkflowRule.levels)
                 .selectinload(ApprovalLevel.approvers))
    statement = select(ApprovalWorkflow).where(
        ApprovalWorkflow.company_id == company_id, ApprovalWorkflow.id == workflow_id
    ).options(
        approvers.joinedload(ApprovalLevelAssignee.role),
        approvers.joinedload(ApprovalLevelAssignee.member).joinedload(CompanyMembership.user),
    )
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return db.session.scalar(statement)


def family(family_id) -> list[ApprovalWorkflow]:
    return db.session.scalars(
        select(ApprovalWorkflow).where(ApprovalWorkflow.family_id == family_id)
        .order_by(ApprovalWorkflow.version).execution_options(populate_existing=True)
    ).all()


def serialise_activation(company_id, doc_type: str) -> None:
    """Two admins activating at once must not both pass the overlap check."""
    db.session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                       {"key": f"approval-workflow:{company_id}:{doc_type}"})


def same_scope(workflow: ApprovalWorkflow) -> list[ApprovalWorkflow]:
    """Other active workflows for exactly the same documents."""
    return db.session.scalars(select(ApprovalWorkflow).where(
        ApprovalWorkflow.company_id == workflow.company_id,
        ApprovalWorkflow.doc_type == workflow.doc_type,
        ApprovalWorkflow.project_id.is_not_distinct_from(workflow.project_id),
        ApprovalWorkflow.department_id.is_not_distinct_from(workflow.department_id),
        ApprovalWorkflow.status == "ACTIVE",
        ApprovalWorkflow.family_id != workflow.family_id,
    )).all()


def matching_workflow(company_id, doc_type: str, project_id, department_id,
                      day: date) -> ApprovalWorkflow | None:
    """The most specific active one: project and department, project, department, all."""
    found = db.session.scalar(select(ApprovalWorkflow.id).where(
        ApprovalWorkflow.company_id == company_id,
        ApprovalWorkflow.doc_type == doc_type,
        ApprovalWorkflow.status == "ACTIVE",
        or_(ApprovalWorkflow.project_id.is_(None), ApprovalWorkflow.project_id == project_id),
        or_(ApprovalWorkflow.department_id.is_(None),
            ApprovalWorkflow.department_id == department_id),
        or_(ApprovalWorkflow.effective_from.is_(None), ApprovalWorkflow.effective_from <= day),
        or_(ApprovalWorkflow.effective_to.is_(None), ApprovalWorkflow.effective_to >= day),
    ).order_by(ApprovalWorkflow.project_id.is_(None), ApprovalWorkflow.department_id.is_(None))
     .limit(1))
    return found and workflow(company_id, found)


def role(company_id, role_id) -> Role | None:
    return db.session.scalar(
        select(Role).where(Role.company_id == company_id, Role.id == role_id))


def project(company_id, project_id) -> Project | None:
    return db.session.scalar(
        select(Project).where(Project.company_id == company_id, Project.id == project_id))


def department(company_id, department_id) -> Department | None:
    return db.session.scalar(select(Department).where(
        Department.company_id == company_id, Department.id == department_id))


# ---- people

def role_holders(company_id, role_id, project_id) -> list[CompanyMembership]:
    """project_id None: people who have the role for the whole company."""
    return db.session.scalars(
        select(CompanyMembership).join(CompanyMembership.user)
        .join(RoleAssignment, RoleAssignment.membership_id == CompanyMembership.id)
        .options(contains_eager(CompanyMembership.user))
        .where(CompanyMembership.company_id == company_id, RoleAssignment.role_id == role_id,
               RoleAssignment.project_id.is_not_distinct_from(project_id))
        .order_by(User.full_name, User.id)
    ).all()


def _active_members(company_id, q: str | None):
    statement = (
        select(CompanyMembership).join(CompanyMembership.user)
        .options(contains_eager(CompanyMembership.user),
                 joinedload(CompanyMembership.department))
        .where(CompanyMembership.company_id == company_id,
               CompanyMembership.is_active, User.is_active)
        .order_by(User.full_name, User.id)
    )
    return statement.where(User.full_name.icontains(q, autoescape=True)) if q else statement


def colleagues(company_id, user_id, q: str | None):
    return _active_members(company_id, q).where(CompanyMembership.user_id != user_id)


def possible_approvers(company_id, module: str, project_id,
                       q: str | None) -> list[CompanyMembership]:
    """People with a role that lets them approve here. resolver.may_approve() decides."""
    return db.session.scalars(_active_members(company_id, q).where(
        CompanyMembership.id.in_(
            select(RoleAssignment.membership_id)
            .join(role_permissions, role_permissions.c.role_id == RoleAssignment.role_id)
            .join(Permission, Permission.id == role_permissions.c.permission_id)
            .where(Permission.module == module, Permission.action == "approve",
                   or_(RoleAssignment.project_id.is_(None),
                       RoleAssignment.project_id == project_id))))).all()


def roles(company_id, q: str | None):
    statement = select(Role).where(Role.company_id == company_id).order_by(Role.name, Role.id)
    return statement.where(Role.name.icontains(q, autoescape=True)) if q else statement


def department_head(company_id, department_id) -> CompanyMembership | None:
    found = department(company_id, department_id) if department_id else None
    return found.head if found and found.is_active else None


# ---- delegations

def _in_force(day: date):
    return and_(ApprovalDelegation.ended_at.is_(None),
                ApprovalDelegation.starts_on <= day, ApprovalDelegation.ends_on >= day)


def delegation_for(company_id, user_id, doc_type: str, project_id,
                   day: date) -> ApprovalDelegation | None:
    return db.session.scalar(select(ApprovalDelegation).where(
        ApprovalDelegation.company_id == company_id,
        ApprovalDelegation.delegator_id == user_id, _in_force(day),
        or_(ApprovalDelegation.doc_type.is_(None), ApprovalDelegation.doc_type == doc_type),
        or_(ApprovalDelegation.project_id.is_(None), ApprovalDelegation.project_id == project_id),
    ).order_by(ApprovalDelegation.project_id.is_(None), ApprovalDelegation.doc_type.is_(None))
     .limit(1))


def overlapping_delegation(row: ApprovalDelegation) -> bool:
    return db.session.scalar(select(ApprovalDelegation.id).where(
        ApprovalDelegation.company_id == row.company_id,
        ApprovalDelegation.delegator_id == row.delegator_id,
        ApprovalDelegation.doc_type.is_not_distinct_from(row.doc_type),
        ApprovalDelegation.project_id.is_not_distinct_from(row.project_id),
        ApprovalDelegation.ended_at.is_(None),
        ApprovalDelegation.starts_on <= row.ends_on, ApprovalDelegation.ends_on >= row.starts_on,
    ).limit(1)) is not None


def delegations(company_id, user_id, query: dict):
    """user_id None: everyone's."""
    statement = select(ApprovalDelegation).where(
        ApprovalDelegation.company_id == company_id
    ).options(
        joinedload(ApprovalDelegation.delegator), joinedload(ApprovalDelegation.delegate)
    ).order_by(ApprovalDelegation.starts_on.desc(), ApprovalDelegation.id)
    if user_id:
        statement = statement.where(or_(ApprovalDelegation.delegator_id == user_id,
                                        ApprovalDelegation.delegate_id == user_id))
    if query["in_force_on"]:
        statement = statement.where(_in_force(query["in_force_on"]))
    return statement


def delegation(company_id, delegation_id) -> ApprovalDelegation | None:
    return db.session.scalar(select(ApprovalDelegation).where(
        ApprovalDelegation.company_id == company_id, ApprovalDelegation.id == delegation_id))


def lock_member(membership_id) -> None:
    db.session.execute(select(CompanyMembership.id).where(CompanyMembership.id == membership_id)
                       .with_for_update())


# ---- running approvals

def _with_document(statement):
    document = joinedload(ApprovalInstance.document)
    return statement.options(document.joinedload(Document.project),
                             document.joinedload(Document.created_by),
                             joinedload(ApprovalInstance.requester),
                             selectinload(ApprovalInstance.levels))


def instances(company_id, query: dict):
    statement = _with_document(select(ApprovalInstance)).where(
        ApprovalInstance.company_id == company_id
    ).order_by(ApprovalInstance.started_at.desc(), ApprovalInstance.id)
    if query["status"]:
        statement = statement.where(ApprovalInstance.status == query["status"])
    return statement


def instance(company_id, instance_id) -> ApprovalInstance | None:
    return db.session.scalar(_with_document(select(ApprovalInstance)).where(
        ApprovalInstance.company_id == company_id, ApprovalInstance.id == instance_id))


def lock_instance(instance_id) -> ApprovalInstance:
    """Also reads the levels again: they may have changed while waiting for the lock."""
    return db.session.scalar(
        select(ApprovalInstance).where(ApprovalInstance.id == instance_id)
        .options(selectinload(ApprovalInstance.levels))
        .with_for_update().execution_options(populate_existing=True))


def open_instance_id(document_id):
    return db.session.scalar(select(ApprovalInstance.id).where(
        ApprovalInstance.document_id == document_id, ApprovalInstance.status.in_(OPEN_INSTANCE)))


def last_cycle(document_id) -> int:
    return db.session.scalar(select(func.coalesce(func.max(ApprovalInstance.cycle_no), 0))
                             .where(ApprovalInstance.document_id == document_id))


def cycle(document_id, cycle_no: int) -> ApprovalInstance | None:
    return db.session.scalar(select(ApprovalInstance).where(
        ApprovalInstance.document_id == document_id, ApprovalInstance.cycle_no == cycle_no))


def cycles(company_id, document_id) -> list[ApprovalInstance]:
    return db.session.scalars(_with_document(select(ApprovalInstance)).where(
        ApprovalInstance.company_id == company_id, ApprovalInstance.document_id == document_id
    ).order_by(ApprovalInstance.cycle_no)).all()


def history(instance_ids) -> list[ApprovalHistory]:
    return db.session.scalars(
        select(ApprovalHistory).where(ApprovalHistory.instance_id.in_(instance_ids))
        .options(joinedload(ApprovalHistory.actor), joinedload(ApprovalHistory.on_behalf_of))
        .order_by(ApprovalHistory.id)
    ).all()


# ---- tasks

def _tasks():
    instance = contains_eager(ApprovalTask.instance)
    document = instance.contains_eager(ApprovalInstance.document)
    return (select(ApprovalTask)
            .join(ApprovalTask.instance).join(ApprovalInstance.document)
            .options(document.joinedload(Document.project),
                     document.joinedload(Document.created_by),
                     instance.joinedload(ApprovalInstance.requester),
                     instance.selectinload(ApprovalInstance.levels),
                     joinedload(ApprovalTask.assignee), joinedload(ApprovalTask.on_behalf_of)))


def inbox(company_ids, user_id):
    """Decisions to make, and questions about my own documents to answer."""
    mine = or_(ApprovalInstance.requester_id == user_id, Document.created_by_id == user_id)
    return _tasks().where(
        ApprovalTask.company_id.in_(company_ids) if company_ids else false(),
        ApprovalInstance.status == "PENDING",
        or_(and_(ApprovalTask.assignee_id == user_id, ApprovalTask.status == "PENDING"),
            and_(ApprovalTask.status == "WAITING_REPLY", mine)),
    ).order_by(ApprovalTask.due_at.asc().nulls_last(), ApprovalTask.assigned_at, ApprovalTask.id)


def tasks_of(company_ids, user_id, query: dict):
    mine = ApprovalTask.assignee_id == user_id
    if query["document_id"]:  # on a document's page, also questions its writer must answer
        mine = or_(mine, and_(ApprovalTask.status == "WAITING_REPLY", or_(
            ApprovalInstance.requester_id == user_id, Document.created_by_id == user_id)))
    statement = _tasks().where(
        ApprovalTask.company_id.in_(company_ids) if company_ids else false(), mine,
    ).order_by(ApprovalTask.assigned_at.desc(), ApprovalTask.id)
    if query["status"]:
        statement = statement.where(ApprovalTask.status == query["status"])
    if query["document_id"]:
        statement = statement.where(ApprovalInstance.document_id == query["document_id"])
    return statement


def task(task_id) -> ApprovalTask | None:
    """The caller must check the company. Row-level security hides other companies'."""
    return db.session.scalar(_tasks().where(ApprovalTask.id == task_id))


def lock_task(task_id) -> ApprovalTask:
    return db.session.scalar(
        select(ApprovalTask).where(ApprovalTask.id == task_id)
        .with_for_update().execution_options(populate_existing=True))


def tasks_in(instance_ids) -> list[ApprovalTask]:
    return db.session.scalars(
        select(ApprovalTask).where(ApprovalTask.instance_id.in_(instance_ids))
        .options(joinedload(ApprovalTask.assignee), joinedload(ApprovalTask.on_behalf_of))
        .order_by(ApprovalTask.level_no, ApprovalTask.assigned_at, ApprovalTask.id)
    ).all()
