"""Setting up workflows. Nothing here is hardcoded: amounts, levels and people all
come from the company's own setup."""
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from app.common.errors import Conflict, NotFound, ValidationError
from app.common.records import assign, check_version, paginate
from app.core import audit_engine
from app.core.approval_engine import repository, resolver
from app.core.document_engine import registry
from app.core.tenant_management.context import Tenant, find_member, today_in
from app.extensions import db
from app.models.approval_workflow import (
    ApprovalLevel, ApprovalLevelAssignee, ApprovalWorkflow, ApprovalWorkflowRule,
)

DETAILS = ("name", "project_id", "department_id", "effective_from", "effective_to",
           "minor_change_policy")
LEVEL = ("name", "completion", "min_approvals", "remarks_required", "allow_delegation",
         "sla_hours")


def list_workflows(tenant: Tenant, query: dict) -> dict:
    return paginate(repository.workflows(tenant.company.id, query), query)


def list_roles(tenant: Tenant, query: dict) -> dict:
    return paginate(repository.roles(tenant.company.id, query["q"]), query)


def get_workflow(tenant: Tenant, workflow_id, *, lock=False) -> ApprovalWorkflow:
    workflow = repository.workflow(tenant.company.id, workflow_id, lock=lock)
    if workflow is None:
        raise NotFound
    return workflow


def create_workflow(tenant: Tenant, data: dict) -> ApprovalWorkflow:
    if registry.find(data["doc_type"]) is None:
        raise ValidationError(fields={"doc_type": ["Unknown document type."]})
    workflow = _new_version(tenant, data["doc_type"], uuid.uuid4(), 1)
    _fill(tenant, workflow, data)
    _audit("approval_workflow.created", workflow, after=_state(workflow))
    db.session.commit()
    return get_workflow(tenant, workflow.id)


def update_workflow(tenant: Tenant, workflow_id, data: dict) -> ApprovalWorkflow:
    """Drafts are changed in place. A workflow that has been active is history, so
    editing it makes a new draft version, and the old one works until that is activated."""
    workflow = get_workflow(tenant, workflow_id, lock=True)
    check_version(workflow, data["row_version"])
    before = _state(workflow)
    if workflow.status != "DRAFT":
        versions = repository.family(workflow.family_id)
        if any(version.status == "DRAFT" for version in versions):
            raise Conflict("This workflow already has a draft version. Edit that one.",
                           code="DRAFT_EXISTS")
        workflow = _new_version(tenant, workflow.doc_type, workflow.family_id,
                                versions[-1].version + 1)
    _fill(tenant, workflow, data)
    workflow.updated_at = datetime.now(UTC)
    db.session.flush()
    _audit("approval_workflow.updated", workflow, before, _state(workflow))
    db.session.commit()
    return get_workflow(tenant, workflow.id)


def delete_draft(tenant: Tenant, workflow_id) -> None:
    workflow = get_workflow(tenant, workflow_id, lock=True)
    if workflow.status != "DRAFT":
        raise Conflict("Only drafts can be deleted. Deactivate this workflow instead.",
                       code="WORKFLOW_IN_USE")
    _audit("approval_workflow.deleted", workflow, before=_state(workflow))
    db.session.delete(workflow)
    db.session.commit()


def activate(tenant: Tenant, workflow_id, row_version: int) -> ApprovalWorkflow:
    workflow = get_workflow(tenant, workflow_id)
    repository.serialise_activation(tenant.company.id, workflow.doc_type)
    workflow = get_workflow(tenant, workflow_id, lock=True)
    check_version(workflow, row_version)
    if workflow.status == "ACTIVE":
        return workflow
    today = today_in(tenant.company)
    problems = _setup_problems(workflow, today)
    if problems:
        raise ValidationError("This workflow is not ready.", code="WORKFLOW_NOT_READY",
                              fields={"rules": problems})
    for other in repository.same_scope(workflow):
        if _overlap(workflow, other):
            raise Conflict(f"The workflow \"{other.name}\" is already active for the same "
                           "documents and dates.", code="WORKFLOW_OVERLAP")
    _replace_older_versions(workflow, today)
    workflow.status = "ACTIVE"
    workflow.activated_at = datetime.now(UTC)
    _audit("approval_workflow.activated", workflow, after=_state(workflow))
    db.session.commit()
    return get_workflow(tenant, workflow.id)


def deactivate(tenant: Tenant, workflow_id, row_version: int) -> ApprovalWorkflow:
    """Running approvals continue on their own copy."""
    workflow = get_workflow(tenant, workflow_id, lock=True)
    check_version(workflow, row_version)
    if workflow.status != "ACTIVE":
        raise Conflict("This workflow is not active.", code="WORKFLOW_NOT_ACTIVE")
    workflow.status = "INACTIVE"
    _audit("approval_workflow.deactivated", workflow)
    db.session.commit()
    return get_workflow(tenant, workflow.id)


def preview(tenant: Tenant, workflow_id, data: dict) -> dict:
    """Who would approve an example document, today and with this workflow."""
    workflow = get_workflow(tenant, workflow_id)
    company_id = tenant.company.id
    project = repository.project(company_id, data["project_id"])
    if project is None:
        raise ValidationError(fields={"project_id": ["Not found."]})
    if data["department_id"] and not repository.department(company_id, data["department_id"]):
        raise ValidationError(fields={"department_id": ["Not found."]})
    requester = data["requester_user_id"]
    if requester and not find_member(company_id, requester):
        raise ValidationError(fields={"requester_user_id": ["Not an active user."]})
    rule = band_for(workflow, data["amount"])
    if rule is None:
        raise ValidationError(fields={"amount": ["No amount band covers this amount."]})
    subject = resolver.Subject(
        company=tenant.company, project=project, department_id=data["department_id"],
        doc_type=workflow.doc_type, module=registry.get(workflow.doc_type).module,
        creator_id=requester, requesters=frozenset({requester}),
    )
    levels = []
    for level in freeze(workflow, rule)["levels"]:
        found = resolver.find(subject, level)
        levels.append({
            **{name: level[name] for name in ("level_no", "name", "completion", "min_approvals")},
            "problem": found.problem,
            "approvers": [{
                "id": person.member.user.id, "full_name": person.member.user.full_name,
                "on_behalf_of": person.on_behalf_of and person.on_behalf_of.user,
            } for person in found.approvers],
        })
    return {"min_amount": rule.min_amount, "max_amount": rule.max_amount, "levels": levels}


# ---- used while approvals run

def band_for(workflow: ApprovalWorkflow, amount: Decimal) -> ApprovalWorkflowRule | None:
    """min < amount <= max, so no amount falls between two bands. Zero is in the first."""
    for rule in sorted(workflow.rules, key=lambda rule: rule.min_amount):
        if (rule.min_amount < amount or amount == rule.min_amount == 0) and (
                rule.max_amount is None or amount <= rule.max_amount):
            return rule
    return None


def freeze(workflow: ApprovalWorkflow, rule: ApprovalWorkflowRule) -> dict:
    """The copy an approval keeps. Later edits do not change it."""
    return {
        "name": workflow.name, "version": workflow.version,
        "minor_change_policy": workflow.minor_change_policy,
        "rule_id": str(rule.id), "min_amount": str(rule.min_amount),
        "max_amount": None if rule.max_amount is None else str(rule.max_amount),
        "levels": [{
            "level_no": level.level_no, **{name: getattr(level, name) for name in LEVEL},
            "slots": [{
                "type": slot.resolver_type, "holder_rule": slot.holder_rule,
                "role_id": str(slot.role_id) if slot.role_id else None,
                "role_name": slot.role.name if slot.role else None,
                "user_id": str(slot.member.user_id) if slot.member else None,
                "user_name": slot.member.user.full_name if slot.member else None,
            } for slot in level.approvers],
        } for level in rule.levels],
    }


# ---- internal

def _new_version(tenant: Tenant, doc_type: str, family_id, version: int) -> ApprovalWorkflow:
    return ApprovalWorkflow(
        id=uuid.uuid4(), company_id=tenant.company.id, family_id=family_id, version=version,
        doc_type=doc_type, status="DRAFT", created_by_id=tenant.user.id,
    )


def _fill(tenant: Tenant, workflow: ApprovalWorkflow, data: dict) -> None:
    company_id = tenant.company.id
    if data["project_id"] and not repository.project(company_id, data["project_id"]):
        raise ValidationError(fields={"project_id": ["Not found."]})
    if data["department_id"] and not repository.department(company_id, data["department_id"]):
        raise ValidationError(fields={"department_id": ["Not found."]})
    rules = [_rule(tenant, rule, f"rules.{number}")
             for number, rule in enumerate(data["rules"])]
    assign(workflow, data, DETAILS)
    db.session.add(workflow)
    workflow.rules = rules
    db.session.flush()


def _rule(tenant: Tenant, data: dict, path: str) -> ApprovalWorkflowRule:
    company_id = tenant.company.id
    levels = []
    for number, level in enumerate(data["levels"], 1):
        inside = f"{path}.levels.{number - 1}.approvers"
        levels.append(ApprovalLevel(
            company_id=company_id, level_no=number, **{name: level[name] for name in LEVEL},
            approvers=[_slot(tenant, slot, position, f"{inside}.{position - 1}")
                       for position, slot in enumerate(level["approvers"], 1)],
        ))
    return ApprovalWorkflowRule(company_id=company_id, min_amount=data["min_amount"],
                                max_amount=data["max_amount"], levels=levels)


def _slot(tenant: Tenant, data: dict, number: int, path: str) -> ApprovalLevelAssignee:
    role = member = None
    if data["type"].startswith("ROLE"):
        role = repository.role(tenant.company.id, data["role_id"])
        if role is None:
            raise ValidationError(fields={f"{path}.role_id": ["Not found."]})
    elif data["type"] == "USER":
        member = find_member(tenant.company.id, data["user_id"])
        if member is None:
            raise ValidationError(fields={f"{path}.user_id": ["Not an active user."]})
    return ApprovalLevelAssignee(
        company_id=tenant.company.id, slot_no=number, resolver_type=data["type"],
        role=role, member=member, holder_rule=data["holder_rule"],
    )


def _setup_problems(workflow: ApprovalWorkflow, today: date) -> list[str]:
    """Every amount must have exactly one band."""
    problems = []
    if workflow.effective_to and workflow.effective_to < today:
        problems.append("The end date is in the past.")
    reached = Decimal(0)
    for number, rule in enumerate(sorted(workflow.rules, key=lambda rule: rule.min_amount), 1):
        if reached is None or rule.min_amount < reached:
            problems.append(f"Amount band {number} overlaps the one before it.")
        elif rule.min_amount > reached:
            problems.append(f"No band covers amounts above {reached} up to {rule.min_amount}.")
        reached = rule.max_amount
    if reached is not None:
        problems.append(f"No band covers amounts above {reached}. "
                        "Leave the last band without a maximum.")
    return problems


def _overlap(one: ApprovalWorkflow, two: ApprovalWorkflow) -> bool:
    def starts_by_the_end(first, second):
        return (first.effective_from is None or second.effective_to is None
                or first.effective_from <= second.effective_to)
    return starts_by_the_end(one, two) and starts_by_the_end(two, one)


def _replace_older_versions(workflow: ApprovalWorkflow, today: date) -> None:
    """A version that starts later lets the current one run until the day before."""
    start = workflow.effective_from
    for other in repository.family(workflow.family_id):
        if other.id == workflow.id or other.status != "ACTIVE":
            continue
        starts_first = start and (other.effective_from is None or other.effective_from < start)
        if start and start > today and starts_first:
            if other.effective_to is None or other.effective_to >= start:
                other.effective_to = start - timedelta(days=1)
        else:
            other.status = "INACTIVE"


def _state(workflow: ApprovalWorkflow) -> dict:
    return audit_engine.snapshot(workflow, ("doc_type", "version", "status", *DETAILS)) | {
        "rules": [freeze(workflow, rule) for rule in workflow.rules]}


def _audit(action, workflow, before=None, after=None) -> None:
    audit_engine.record(action, "approval_workflow", workflow.id,
                        company_id=workflow.company_id, before=before, after=after)
