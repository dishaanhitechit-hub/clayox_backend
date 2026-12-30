"""Running approvals.

Modules call submit() inside their own transaction and commit it themselves. The
functions for the engine's own routes commit.

Every change locks in the same order: document, approval, task. When two people
decide at the same moment, the second one waits and then sees the new state.
"""
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from flask import g

from app.common.errors import Conflict, NotFound, PermissionDenied, ValidationError
from app.common.records import check_version, paginate
from app.core.approval_engine import progress, repository, resolver, workflows
from app.core.approval_engine.repository import OPEN_TASK
from app.core.authorization import allows, approves_something, registry as permissions
from app.core.document_engine import registry
from app.core.document_engine import service as documents
from app.core.document_engine.statuses import (
    APPROVED, CANCELLED, PARTIALLY_APPROVED, PENDING_APPROVAL, REJECTED, RETURNED, SUBMITTED,
)
from app.core.event_engine import publish
from app.core.tenant_management.context import Tenant, find_member, my_tenants, today_in
from app.extensions import db
from app.models.approval_history import ApprovalHistory
from app.models.approval_instance import ApprovalInstance, ApprovalInstanceLevel, ApprovalTask
from app.models.document import Document
from app.models.membership import CompanyMembership


# ---- for modules

def submit(tenant: Tenant, document: Document, row_version: int) -> Document:
    """Send a draft or a returned document for approval. The module has checked the
    user's rights and its own rules, and commits afterwards."""
    document = documents.lock(tenant, document.id)
    check_version(document, row_version)
    documents.transition(tenant, document, SUBMITTED)
    instance = ApprovalInstance(
        company_id=document.company_id, document=document,
        cycle_no=repository.last_cycle(document.id) + 1, revision_no=document.current_revision,
        amount=document.amount, department_id=document.department_id, requester=tenant.user,
        status="CONFIG_ERROR", problems=[],
    )
    db.session.add(instance)
    db.session.flush()
    _begin(tenant, instance, document)
    return document


@registry.on_status_change
def close_when_cancelled(tenant: Tenant, document: Document) -> None:
    """However a document is cancelled, nobody can approve it afterwards."""
    if document.status != CANCELLED:
        return
    instance_id = repository.open_instance_id(document.id)
    if instance_id:
        instance = repository.lock_instance(instance_id)
        _finish(instance, CANCELLED)
        _log(tenant, instance, "CANCELLED", level_no=instance.current_level)
        db.session.flush()


# ---- starting

def _begin(tenant: Tenant, instance: ApprovalInstance, document: Document) -> None:
    """Choose the workflow and check every level before the first one starts."""
    kind = registry.get(document.doc_type)
    workflow = repository.matching_workflow(
        document.company_id, document.doc_type, document.project_id, document.department_id,
        today_in(tenant.company))
    rule = workflow and workflows.band_for(workflow, document.amount)
    if rule is None:
        _block(tenant, instance, document, [{"level_no": None, "reason": (
            f"There is no active workflow for {kind.label} in project {document.project.code}.")}])
        return
    instance.workflow_id = workflow.id
    instance.workflow_snapshot = workflows.freeze(workflow, rule)
    kept = _levels_to_keep(instance, document)
    subject = _subject(tenant, instance, document)
    problems = []
    for level in instance.workflow_snapshot["levels"]:
        if level["level_no"] not in kept:
            found = resolver.find(subject, level)
            if found.problem:
                problems.append({"level_no": level["level_no"], "reason": found.problem})
    if problems:
        _block(tenant, instance, document, problems)
        return

    now = datetime.now(UTC)
    instance.status, instance.problems = "PENDING", []
    db.session.add_all(ApprovalInstanceLevel(
        company_id=instance.company_id, instance_id=instance.id, level_no=level["level_no"],
        status="CARRIED_FORWARD" if level["level_no"] in kept else "WAITING",
        finished_at=now if level["level_no"] in kept else None,
    ) for level in instance.workflow_snapshot["levels"])
    db.session.flush()
    db.session.refresh(instance, ["levels"])
    details = {"cycle": instance.cycle_no, "workflow": workflow.name, "version": workflow.version}
    documents.transition(tenant, document, PENDING_APPROVAL, details=details)
    _log(tenant, instance, "STARTED", details=details)
    if kept:
        details = {"levels": sorted(kept), "from_cycle": instance.cycle_no - 1}
        _log(tenant, instance, "CARRIED_FORWARD", details=details)
        documents.record_event(tenant, document, "APPROVALS_CARRIED_FORWARD", details=details)
    _start_level(tenant, instance, document, min(
        level.level_no for level in instance.levels if level.status == "WAITING"))


def _levels_to_keep(instance: ApprovalInstance, document: Document) -> set[int]:
    """After a return, levels that stay approved: only if the workflow allows it, and
    nothing the approvers decided about is different."""
    if instance.workflow_snapshot["minor_change_policy"] != "CARRY_FORWARD":
        return set()
    before = repository.cycle(document.id, instance.cycle_no - 1)
    same = (
        before is not None and before.status == RETURNED
        and before.workflow_id == instance.workflow_id
        and before.workflow_snapshot["rule_id"] == instance.workflow_snapshot["rule_id"]
        and before.amount == instance.amount
        and before.department_id == instance.department_id
        and not documents.changed_significantly(document, before.revision_no, before.started_at)
    )
    return {level.level_no for level in before.levels
            if level.status in ("COMPLETED", "CARRIED_FORWARD")} if same else set()


def _start_level(tenant: Tenant, instance: ApprovalInstance, document: Document, level_no: int,
                 stand_in: CompanyMembership | None = None) -> None:
    rules = _level_rules(instance, level_no)
    instance.current_level = level_no
    found = resolver.find(_subject(tenant, instance, document), rules, stand_in)
    if found.problem:
        _block(tenant, instance, document, [{"level_no": level_no, "reason": found.problem}])
        return
    now = datetime.now(UTC)
    instance.status, instance.problems = "PENDING", []
    level = _level(instance, level_no)
    level.status, level.unit_count, level.started_at = "ACTIVE", found.unit_count, now
    due_at = now + timedelta(hours=rules["sla_hours"]) if rules["sla_hours"] else None
    for person in found.approvers:
        task = _add_task(tenant, instance, level_no, person.member.user, sorted(person.units),
                         due_at, person.on_behalf_of and person.on_behalf_of.user)
        _log(tenant, instance, "ASSIGNED", task=task, on_behalf_of_id=task.on_behalf_of_id,
             details={"assignee": person.member.user.full_name})
    documents.record_event(tenant, document, "APPROVAL_ASSIGNED", details={
        "level": level_no, "level_name": rules["name"], "cycle": instance.cycle_no,
        "approvers": [person.member.user.full_name for person in found.approvers],
    })


def _block(tenant: Tenant, instance: ApprovalInstance, document: Document,
           problems: list[dict]) -> None:
    """Nobody can approve. The document waits until an admin has fixed the setup:
    a level is never skipped."""
    instance.status, instance.problems = "CONFIG_ERROR", problems
    details = {"cycle": instance.cycle_no, "problems": problems}
    _log(tenant, instance, "BLOCKED", level_no=instance.current_level, details=details)
    documents.record_event(tenant, document, "APPROVAL_BLOCKED", details=details)
    _publish("approval.blocked", instance, problems=problems)
    db.session.flush()


# ---- decisions

def approve(task_id, revision_no: int, remarks: str | None) -> ApprovalTask:
    tenant, document, instance, task = _open_task(task_id)
    if _already_done(tenant, task, "APPROVED"):
        return task
    _check_decision(tenant, document, instance, task, "approve", revision_no)
    rules = _level_rules(instance, task.level_no)
    if rules["remarks_required"] and not remarks:
        raise ValidationError(fields={"remarks": ["Remarks are required at this level."]})
    _close_task(task, "APPROVED", remarks)
    _log(tenant, instance, "APPROVED", task=task, remarks=remarks,
         on_behalf_of_id=task.on_behalf_of_id)

    level = _level(instance, task.level_no)
    in_level = [row for row in repository.tasks_in([instance.id]) if row.level_no == task.level_no]
    given = [row.units for row in in_level if row.status == "APPROVED"]
    reached = progress.count(rules["completion"], given)
    complete = reached >= progress.needed(rules, level.unit_count)
    for row in in_level:
        # Colleagues whose approval would add nothing any more are released.
        if row.status in OPEN_TASK and (
                complete or progress.count(rules["completion"], [*given, row.units]) == reached):
            _close_task(row, "CLOSED")
            _log(tenant, instance, "CLOSED", task=row)

    last = complete and task.level_no == instance.workflow_snapshot["levels"][-1]["level_no"]
    details = {"level": task.level_no, "level_name": rules["name"], "cycle": instance.cycle_no,
               "level_complete": complete, "final": last}
    if task.on_behalf_of:
        details["on_behalf_of"] = task.on_behalf_of.full_name
    if complete:
        level.status, level.finished_at = "COMPLETED", datetime.now(UTC)
        _log(tenant, instance, "LEVEL_COMPLETED", level_no=task.level_no)
    if last:
        _finish(instance, APPROVED)
        documents.transition(tenant, document, APPROVED, remarks=remarks, details=details)
        registry.get(document.doc_type).hooks.on_approved(tenant, document)
    elif complete and document.status == PENDING_APPROVAL:
        documents.transition(tenant, document, PARTIALLY_APPROVED, remarks=remarks,
                             details=details)
    else:
        documents.record_event(tenant, document, "DOCUMENT_APPROVED", remarks=remarks,
                               details=details)
    if complete and not last:
        _start_level(tenant, instance, document, task.level_no + 1)
    db.session.commit()
    return task


def reject(task_id, revision_no: int, remarks: str) -> ApprovalTask:
    """Final. The document cannot be sent again."""
    return _stop(task_id, revision_no, remarks, "reject", REJECTED,
                 lambda kind: kind.hooks.on_rejected)


def return_for_correction(task_id, revision_no: int, remarks: str) -> ApprovalTask:
    return _stop(task_id, revision_no, remarks, "return", RETURNED,
                 lambda kind: kind.hooks.on_returned)


def _stop(task_id, revision_no: int, remarks: str, action: str, status: str,
          hook: Callable) -> ApprovalTask:
    """One person is enough to reject or return, at any level."""
    tenant, document, instance, task = _open_task(task_id)
    if _already_done(tenant, task, status):
        return task
    _check_decision(tenant, document, instance, task, action, revision_no)
    _close_task(task, status, remarks)
    _log(tenant, instance, status, task=task, remarks=remarks,
         on_behalf_of_id=task.on_behalf_of_id)
    details = {"level": task.level_no, "cycle": instance.cycle_no,
               "level_name": _level_rules(instance, task.level_no)["name"]}
    if task.on_behalf_of:
        details["on_behalf_of"] = task.on_behalf_of.full_name
    _finish(instance, status)
    documents.transition(tenant, document, status, remarks=remarks, details=details)
    hook(registry.get(document.doc_type))(tenant, document)
    db.session.commit()
    return task


def ask(task_id, revision_no: int, question: str) -> ApprovalTask:
    """The task waits for the requester's answer. The document stays locked."""
    tenant, document, instance, task = _open_task(task_id)
    if _is_assignee(tenant, task) and task.status == "WAITING_REPLY" and task.question == question:
        return task
    _check_decision(tenant, document, instance, task, "approve", revision_no)
    task.status, task.question, task.answer = "WAITING_REPLY", question, None
    _log(tenant, instance, "CLARIFICATION_REQUESTED", task=task, remarks=question)
    documents.record_event(tenant, document, "CLARIFICATION_REQUESTED", remarks=question,
                           details={"level": task.level_no})
    _publish("approval.clarification_requested", instance, task)
    db.session.commit()
    return task


def answer(task_id, text: str) -> ApprovalTask:
    tenant, document, instance, task = _open_task(task_id)
    if tenant.user.id not in _requesters(instance, document):
        if _may_see(tenant, instance, document, task):
            raise PermissionDenied("Only the requester can answer this question.")
        raise NotFound
    if task.status == "PENDING" and task.answer == text:
        return task
    if instance.status != "PENDING" or task.status != "WAITING_REPLY":
        raise Conflict("This question is no longer open.", code="TASK_CLOSED")
    task.status, task.answer = "PENDING", text
    _log(tenant, instance, "CLARIFICATION_ANSWERED", task=task, remarks=text)
    documents.record_event(tenant, document, "CLARIFICATION_ANSWERED", remarks=text,
                           details={"level": task.level_no})
    _publish("approval.clarification_answered", instance, task)
    db.session.commit()
    return task


def delegate(task_id, revision_no: int, user_id, remarks: str) -> ApprovalTask:
    """Pass one task to a colleague, who then decides on this person's behalf."""
    tenant, document, instance, task = _open_task(task_id)
    if _already_done(tenant, task, "DELEGATED"):
        return task
    _check_decision(tenant, document, instance, task, "approve", revision_no)
    if not _level_rules(instance, task.level_no)["allow_delegation"]:
        raise PermissionDenied("Approvals at this level cannot be passed on.",
                               code="DELEGATION_NOT_ALLOWED")
    _hand_over(tenant, document, instance, task, user_id, remarks, "DELEGATED",
               on_behalf_of=task.on_behalf_of or task.assignee)
    return task


# ---- for people who manage approvals; the route checks approvals.configure

def reassign(tenant: Tenant, task_id, user_id, remarks: str) -> ApprovalTask:
    """Replace an approver, for example one who left."""
    task = repository.task(task_id)
    if task is None or task.company_id != tenant.company.id:
        raise NotFound
    document, instance, task = _lock(tenant, task)
    if instance.status != "PENDING" or task.status not in OPEN_TASK:
        raise Conflict("This task is already finished.", code="TASK_CLOSED")
    return _hand_over(tenant, document, instance, task, user_id, remarks, "REASSIGNED")


def retry(tenant: Tenant, instance_id, user_id=None, remarks: str | None = None,
          ) -> ApprovalInstance:
    """Try again after the setup was fixed. If the approval had already begun, an
    admin can also name a person for the places where nobody was found."""
    instance = _get_instance(tenant, instance_id)
    document = documents.lock(tenant, instance.document_id)
    instance = repository.lock_instance(instance.id)
    if instance.status != "CONFIG_ERROR":
        raise Conflict("This approval is not blocked.", code="NOT_BLOCKED")
    if user_id and instance.current_level is None:
        raise ValidationError(fields={"user_id": [
            "The approval has not begun. Correct the workflow or the roles instead."]})
    stand_in = user_id and _new_approver(tenant, document, instance, user_id,
                                         instance.current_level)
    _log(tenant, instance, "RETRIED", level_no=instance.current_level, remarks=remarks,
         details={"stand_in": stand_in.user.full_name} if stand_in else None)
    if instance.current_level is None:
        _begin(tenant, instance, document)
    else:
        _start_level(tenant, instance, document, instance.current_level, stand_in or None)
    db.session.commit()
    return _get_instance(tenant, instance_id)


def instance_candidates(tenant: Tenant, instance_id, q: str | None) -> list[CompanyMembership]:
    """Who could stand in at the level that is blocked."""
    instance = _get_instance(tenant, instance_id)
    if instance.status != "CONFIG_ERROR" or instance.current_level is None:
        return []
    return _candidates(instance, instance.current_level, q)


def list_instances(tenant: Tenant, query: dict) -> dict:
    return paginate(repository.instances(tenant.company.id, query), query)


def _get_instance(tenant: Tenant, instance_id) -> ApprovalInstance:
    instance = repository.instance(tenant.company.id, instance_id)
    if instance is None:
        raise NotFound
    return instance


# ---- reading

def inbox(query: dict) -> dict:
    """Everything waiting for the signed-in user, from all their companies."""
    return paginate(repository.inbox(list(_tenants()), g.user.id), query)


def my_tasks(query: dict) -> dict:
    return paginate(repository.tasks_of(list(_tenants()), g.user.id, query), query)


def get_task(task_id) -> ApprovalTask:
    tenant, task = _find_task(task_id)
    if not _may_see(tenant, task.instance, task.instance.document, task):
        raise NotFound
    return task


def task_candidates(task_id, q: str | None) -> list[CompanyMembership]:
    """Who could take over this task: for its approver, or someone who may replace them."""
    tenant, task = _find_task(task_id)
    if not (_is_assignee(tenant, task) or allows(tenant, "approvals", "configure", None)):
        raise NotFound
    if task.instance.status != "PENDING" or task.status not in OPEN_TASK:
        return []
    return _candidates(task.instance, task.level_no, q)


def colleagues(tenant: Tenant, query: dict) -> dict:
    """Names, for arranging cover and for choosing approvers. Not a list of all users
    for everybody: only for people who approve something or set approvals up."""
    if not (allows(tenant, "approvals", "configure", None) or approves_something(tenant)):
        raise PermissionDenied
    return paginate(repository.colleagues(tenant.company.id, tenant.user.id, query["q"]), query)


def history(tenant: Tenant, document_id) -> list[ApprovalInstance]:
    """Every cycle of a document the user may view."""
    document = documents.get_document(tenant, document_id)
    return repository.cycles(tenant.company.id, document.id)


def task_actions(task: ApprovalTask) -> list[str]:
    """What the signed-in user can do with this task now."""
    instance = task.instance
    document = instance.document
    tenant = _tenants().get(task.company_id) or g.get("tenant")
    if tenant is None or instance.status != "PENDING" or task.status not in OPEN_TASK:
        return []
    actions = []
    pending = task.status == "PENDING"
    if _is_assignee(tenant, task) and _may_decide(tenant, document, "approve"):
        if pending:
            actions.append("approve")
        actions += [name for name in ("reject", "return")
                    if _may_decide(tenant, document, name)]
        if pending:
            actions.append("clarification")
            if _level_rules(instance, task.level_no)["allow_delegation"]:
                actions.append("delegate")
    if not pending and tenant.user.id in _requesters(instance, document):
        actions.append("clarification-reply")
    if allows(tenant, "approvals", "configure", None):
        actions.append("reassign")
    return actions


def may_view_document(document: Document) -> bool:
    """Admins manage approvals without always having the right to read the document."""
    tenant = _tenants().get(document.company_id) or g.get("tenant")
    return tenant is not None and allows(tenant, document.module, "view", document.project_id)


# ---- checks

def _tenants() -> dict:
    if "my_tenants" not in g:
        g.my_tenants = my_tenants()
    return g.my_tenants


def _find_task(task_id) -> tuple[Tenant, ApprovalTask]:
    """The company comes from the task, so the inbox works across companies."""
    tenants = _tenants()
    task = repository.task(task_id)
    if task is None or task.company_id not in tenants:
        raise NotFound
    return tenants[task.company_id], task


def _open_task(task_id) -> tuple[Tenant, Document, ApprovalInstance, ApprovalTask]:
    tenant, task = _find_task(task_id)
    return (tenant, *_lock(tenant, task))


def _lock(tenant: Tenant, task: ApprovalTask):
    document = documents.lock(tenant, task.instance.document_id)
    instance = repository.lock_instance(task.instance_id)
    return document, instance, repository.lock_task(task.id)


def _already_done(tenant: Tenant, task: ApprovalTask, status: str) -> bool:
    """A double tap, or a retry after a lost reply, gets the same answer again."""
    return _is_assignee(tenant, task) and task.status == status


def _check_decision(tenant: Tenant, document: Document, instance: ApprovalInstance,
                    task: ApprovalTask, action: str, revision_no: int) -> None:
    if not _is_assignee(tenant, task):
        if _may_see(tenant, instance, document, task):
            raise PermissionDenied("This approval is assigned to someone else.")
        raise NotFound
    if tenant.user.id in _requesters(instance, document):
        raise PermissionDenied("You cannot approve your own document.", code="OWN_DOCUMENT")
    if not (_may_decide(tenant, document, "approve") and _may_decide(tenant, document, action)):
        raise PermissionDenied
    if (instance.status != "PENDING" or task.status not in OPEN_TASK
            or task.level_no != instance.current_level
            or document.status not in (PENDING_APPROVAL, PARTIALLY_APPROVED)):
        raise Conflict("This approval is no longer waiting for you.", code="TASK_CLOSED")
    if task.status == "WAITING_REPLY" and action == "approve":
        raise Conflict("Your question has not been answered yet.", code="WAITING_FOR_REPLY")
    if revision_no != document.current_revision:
        raise Conflict("The document has changed. Read the latest version first.",
                       code="REVISION_CHANGED")


def _is_assignee(tenant: Tenant, task: ApprovalTask) -> bool:
    return task.assignee_id == tenant.user.id


def _requesters(instance: ApprovalInstance, document: Document) -> frozenset:
    return frozenset({instance.requester_id, document.created_by_id})


def _may_decide(tenant: Tenant, document: Document, action: str) -> bool:
    """Rights are read again at every decision, not only when the task was given.
    A module may declare separate rights to reject and return."""
    if action not in permissions.get(document.module).actions:
        action = "approve"
    return all(allows(tenant, document.module, right, document.project_id)
               for right in ("view", action))


def _may_see(tenant: Tenant, instance: ApprovalInstance, document: Document,
             task: ApprovalTask) -> bool:
    return (tenant.user.id in {task.assignee_id, task.on_behalf_of_id,
                               *_requesters(instance, document)}
            or allows(tenant, "approvals", "view", None))


def _candidates(instance: ApprovalInstance, level_no: int, q) -> list[CompanyMembership]:
    """The same rules as _new_approver(), which checks the choice again."""
    document = instance.document
    taken = _requesters(instance, document) | {
        row.assignee_id for row in repository.tasks_in([instance.id])
        if row.level_no == level_no and row.status in (*OPEN_TASK, "APPROVED")}
    found = repository.possible_approvers(
        instance.company_id, document.module, document.project_id, q)
    return [member for member in found if member.user_id not in taken
            and resolver.may_approve(member, document.module, document.project_id)][:50]


def _new_approver(tenant: Tenant, document: Document, instance: ApprovalInstance, user_id,
                  level_no: int) -> CompanyMembership:
    """A person chosen by hand must meet the same rules as one found by a workflow."""
    member = find_member(tenant.company.id, user_id)
    if member is None:
        reason = "Not an active user of this company."
    elif member.user_id in _requesters(instance, document):
        reason = "The requester cannot approve their own document."
    elif not resolver.may_approve(member, document.module, document.project_id):
        reason = "This person does not have the right to view and approve this document."
    elif any(row.assignee_id == member.user_id and row.level_no == level_no
             and row.status in (*OPEN_TASK, "APPROVED")
             for row in repository.tasks_in([instance.id])):
        reason = "This person is already an approver at this level."
    else:
        return member
    raise ValidationError(fields={"user_id": [reason]})


# ---- changes

def _hand_over(tenant: Tenant, document: Document, instance: ApprovalInstance,
               task: ApprovalTask, user_id, remarks: str, status: str,
               on_behalf_of=None) -> ApprovalTask:
    member = _new_approver(tenant, document, instance, user_id, task.level_no)
    _close_task(task, status, remarks)
    db.session.flush()
    new = _add_task(tenant, instance, task.level_no, member.user, task.units, task.due_at,
                    on_behalf_of)
    details = {"level": task.level_no, "from": task.assignee.full_name,
               "to": member.user.full_name}
    _log(tenant, instance, status, task=task, remarks=remarks, details=details)
    documents.record_event(tenant, document, f"APPROVAL_{status}", remarks=remarks,
                           details=details)
    db.session.commit()
    return new


def _add_task(tenant: Tenant, instance: ApprovalInstance, level_no: int, user, units: list[int],
              due_at, on_behalf_of) -> ApprovalTask:
    task = ApprovalTask(
        company_id=instance.company_id, instance=instance, level_no=level_no, units=units,
        assignee=user, on_behalf_of=on_behalf_of, status="PENDING", due_at=due_at,
        assigned_at=datetime.now(UTC),
    )
    db.session.add(task)
    db.session.flush()
    _publish("approval.assigned", instance, task)
    return task


def _close_task(task: ApprovalTask, status: str, remarks: str | None = None) -> None:
    task.status, task.remarks, task.acted_at = status, remarks, datetime.now(UTC)


def _finish(instance: ApprovalInstance, status: str) -> None:
    now = datetime.now(UTC)
    instance.status, instance.finished_at = status, now
    for level in instance.levels:
        if level.status in ("ACTIVE", "WAITING"):
            level.status, level.finished_at = "STOPPED", now
    for task in repository.tasks_in([instance.id]):
        if task.status in OPEN_TASK:
            _close_task(task, "CLOSED")


def _subject(tenant: Tenant, instance: ApprovalInstance, document: Document) -> resolver.Subject:
    return resolver.Subject(
        company=tenant.company, project=document.project, department_id=document.department_id,
        doc_type=document.doc_type, module=document.module, creator_id=document.created_by_id,
        requesters=_requesters(instance, document),
    )


def _level_rules(instance: ApprovalInstance, level_no: int) -> dict:
    return next(level for level in instance.workflow_snapshot["levels"]
                if level["level_no"] == level_no)


def _level(instance: ApprovalInstance, level_no: int) -> ApprovalInstanceLevel:
    return next(level for level in instance.levels if level.level_no == level_no)


def _log(tenant: Tenant, instance: ApprovalInstance, action: str, *,
         task: ApprovalTask | None = None, level_no: int | None = None, remarks=None,
         on_behalf_of_id=None, details: dict | None = None) -> None:
    db.session.add(ApprovalHistory(
        company_id=instance.company_id, instance_id=instance.id,
        document_id=instance.document_id, cycle_no=instance.cycle_no,
        revision_no=instance.revision_no, level_no=task.level_no if task else level_no,
        task_id=task.id if task else None, action=action, actor_id=tenant.user.id,
        on_behalf_of_id=on_behalf_of_id, remarks=remarks, details=details or {},
        correlation_id=g.get("correlation_id"),
    ))
    db.session.flush()  # keeps the order of entries


def _publish(event_type: str, instance: ApprovalInstance, task: ApprovalTask | None = None,
             **extra) -> None:
    """Notifications are sent by the worker, so a failing channel changes nothing here."""
    payload = {"instance_id": str(instance.id), "document_id": str(instance.document_id)} | extra
    if task:
        payload |= {"task_id": str(task.id), "assignee_id": str(task.assignee_id)}
    publish(event_type, payload, company_id=instance.company_id)
