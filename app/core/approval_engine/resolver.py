"""Finds the people for a level. Runs when the level starts, so a new Project
Manager is picked up even if the approval began before."""
from dataclasses import dataclass, field
from uuid import UUID

from app.core.approval_engine import progress, repository
from app.core.authorization import grants_of
from app.core.tenant_management.context import find_member, today_in
from app.models.company import Company
from app.models.membership import CompanyMembership
from app.models.project import Project


@dataclass(frozen=True)
class Subject:
    """What needs approval: a document, or an example for the preview."""

    company: Company
    project: Project
    department_id: object
    doc_type: str
    module: str
    creator_id: object
    # The creator and whoever submitted it. They never approve it.
    requesters: frozenset


@dataclass
class Approver:
    member: CompanyMembership
    units: set[int] = field(default_factory=set)
    on_behalf_of: CompanyMembership | None = None


@dataclass
class Found:
    approvers: list[Approver]
    unit_count: int
    problem: str | None


def may_approve(member: CompanyMembership, module: str, project_id) -> bool:
    if not (member.is_active and member.user.is_active):
        return False
    grants = grants_of(member)
    rights = grants.company | grants.projects.get(project_id, frozenset())
    return {f"{module}.view", f"{module}.approve"} <= rights


def find(subject: Subject, level: dict, stand_in: CompanyMembership | None = None) -> Found:
    """stand_in: chosen by an admin for the slots where nobody can be found."""
    approvers: dict = {}  # user id -> Approver
    unit, problems = 0, []
    for slot in level["slots"]:
        holders = _holders(subject, slot)
        suitable = [member for member in holders if member.user_id not in subject.requesters
                    and may_approve(member, subject.module, subject.project.id)]
        if not suitable:
            problems.append(_explain(subject, slot, holders))
            suitable = [stand_in] if stand_in else []
        every = slot["holder_rule"] == "EVERY"
        for member in suitable:
            approvers.setdefault(member.user_id, Approver(member)).units.add(unit)
            unit += every
        unit += not every or not suitable  # an empty slot still counts as missing
    _apply_delegations(subject, approvers)

    people = list(approvers.values())
    needed = progress.needed(level, unit)
    problem = None
    if progress.count(level["completion"], [person.units for person in people]) < needed:
        problem = " ".join(problems) or (
            f"It needs {needed} different people, and only {len(people)} can approve.")
    return Found(people, unit, problem)


def _holders(subject: Subject, slot: dict) -> list[CompanyMembership]:
    company_id = subject.company.id
    match slot["type"]:
        case "ROLE_IN_PROJECT":
            return repository.role_holders(company_id, UUID(slot["role_id"]), subject.project.id)
        case "ROLE_IN_COMPANY":
            return repository.role_holders(company_id, UUID(slot["role_id"]), None)
        case "USER":
            member = find_member(company_id, UUID(slot["user_id"]), active_only=False)
        case "DEPARTMENT_HEAD":
            member = repository.department_head(company_id, subject.department_id)
        case "REPORTING_MANAGER":
            creator = find_member(company_id, subject.creator_id, active_only=False)
            member = creator and creator.reports_to
        case other:
            raise ValueError(f"Unknown approver type: {other}")
    return [member] if member else []


def _explain(subject: Subject, slot: dict, holders: list[CompanyMembership]) -> str:
    who = {
        "ROLE_IN_PROJECT": f"{slot['role_name']} in project {subject.project.code}",
        "ROLE_IN_COMPANY": f"{slot['role_name']} for the whole company",
        "USER": slot["user_name"],
        "DEPARTMENT_HEAD": "Department head",
        "REPORTING_MANAGER": "The requester's manager",
    }[slot["type"]]
    if not holders:
        if slot["type"] == "DEPARTMENT_HEAD" and subject.department_id is None:
            return "Department head: the document has no department."
        return f"{who}: nobody found."
    if all(member.user_id in subject.requesters for member in holders):
        return f"{who}: only the requester, who cannot approve their own document."
    return f"{who}: found, but not active or without the right to view and approve."


def _apply_delegations(subject: Subject, approvers: dict) -> None:
    """Hand over to the colleague who covers. The approver keeps the task if the
    colleague cannot take it, or already has one: that would leave fewer people."""
    today = today_in(subject.company)
    for user_id, approver in list(approvers.items()):
        delegation = repository.delegation_for(
            subject.company.id, user_id, subject.doc_type, subject.project.id, today)
        if delegation is None or delegation.delegate_id in approvers:
            continue
        delegate = find_member(subject.company.id, delegation.delegate_id)
        if (delegate is None or delegate.user_id in subject.requesters
                or not may_approve(delegate, subject.module, subject.project.id)):
            continue
        del approvers[user_id]
        approvers[delegate.user_id] = Approver(delegate, approver.units, approver.member)
