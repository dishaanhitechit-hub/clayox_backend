"""Approving, and setting up who approves.

Task routes need no X-Company-Id header: the company comes from the task, because
the inbox covers every company the user works in.
"""
from flask import g
from flask_smorest import Blueprint

from app.common.schemas import DONE, Done, data_of, page_of
from app.core.approval_engine import delegations, service, views, workflows
from app.core.approval_engine.schemas import (
    CandidateQuery, Colleague, CycleOutput, DecisionInput, DecisionWithReason, DelegateInput, DelegationInput,
    DelegationOutput, DelegationQuery, HistoryQuery, InboxQuery, InstanceOutput, InstanceQuery,
    NameQuery, PreviewInput, PreviewOutput, ReassignInput, ReplyInput, RetryInput, RoleName, RowVersion, TaskOutput,
    TaskQuery, WorkflowCreate, WorkflowDetail, WorkflowOutput, WorkflowQuery, WorkflowUpdate,
)
from app.core.authentication import require_auth
from app.core.authorization import require_permission
from app.core.tenant_management.context import require_company

blp = Blueprint("approvals", __name__, url_prefix="/api/approvals",
                description="Approval inbox, decisions and workflow setup")


# ---- my work

@blp.get("/inbox")
@require_auth
@blp.arguments(InboxQuery, location="query")
@blp.response(200, page_of(TaskOutput))
def inbox(query):
    """Waiting for me, from all my companies: decisions to make and questions to answer."""
    return service.inbox(query)


@blp.get("/tasks")
@require_auth
@blp.arguments(TaskQuery, location="query")
@blp.response(200, page_of(TaskOutput))
def list_tasks(query):
    """All my tasks, also finished ones. Filter by document to show its buttons."""
    return service.my_tasks(query)


@blp.get("/tasks/<uuid:task_id>")
@require_auth
@blp.response(200, data_of(TaskOutput))
def get_task(task_id):
    return {"data": service.get_task(task_id)}


@blp.get("/tasks/<uuid:task_id>/candidates")
@require_auth
@blp.arguments(CandidateQuery, location="query")
@blp.response(200, data_of(Colleague, many=True))
def task_candidates(query, task_id):
    """People who can take this task, for delegate and reassign. At most 50."""
    return {"data": service.task_candidates(task_id, query["q"])}


@blp.post("/tasks/<uuid:task_id>/approve")
@require_auth
@blp.arguments(DecisionInput)
@blp.response(200, data_of(TaskOutput))
def approve(data, task_id):
    """Sending the same decision twice is safe."""
    return {"data": service.approve(task_id, **data)}


@blp.post("/tasks/<uuid:task_id>/reject")
@require_auth
@blp.arguments(DecisionWithReason)
@blp.response(200, data_of(TaskOutput))
def reject(data, task_id):
    """Final: the document cannot be sent again. Use return for corrections."""
    return {"data": service.reject(task_id, **data)}


@blp.post("/tasks/<uuid:task_id>/return")
@require_auth
@blp.arguments(DecisionWithReason)
@blp.response(200, data_of(TaskOutput))
def return_document(data, task_id):
    return {"data": service.return_for_correction(task_id, **data)}


@blp.post("/tasks/<uuid:task_id>/clarification")
@require_auth
@blp.arguments(DecisionWithReason)
@blp.response(200, data_of(TaskOutput))
def ask(data, task_id):
    """Ask the requester a question before deciding."""
    return {"data": service.ask(task_id, data["revision_no"], data["remarks"])}


@blp.post("/tasks/<uuid:task_id>/clarification-reply")
@require_auth
@blp.arguments(ReplyInput)
@blp.response(200, data_of(TaskOutput))
def reply(data, task_id):
    return {"data": service.answer(task_id, data["remarks"])}


@blp.post("/tasks/<uuid:task_id>/delegate")
@require_auth
@blp.arguments(DelegateInput)
@blp.response(200, data_of(TaskOutput))
def delegate(data, task_id):
    """Pass this task to a colleague."""
    return {"data": service.delegate(task_id, **data)}


@blp.get("/history")
@require_company
@blp.arguments(HistoryQuery, location="query")
@blp.response(200, data_of(CycleOutput, many=True))
def history(query):
    """Every approval cycle of one document: levels, people and decisions."""
    return {"data": views.cycles(service.history(g.tenant, query["document_id"]))}


# ---- managing running approvals

@blp.get("/instances")
@require_permission("approvals", "view")
@blp.arguments(InstanceQuery, location="query")
@blp.response(200, page_of(InstanceOutput))
def list_instances(query):
    """status=CONFIG_ERROR lists the documents that wait because nobody can approve."""
    page = service.list_instances(g.tenant, query)
    return page | {"data": views.with_open_tasks(page["data"])}


@blp.get("/instances/<uuid:instance_id>/candidates")
@require_permission("approvals", "configure")
@blp.arguments(CandidateQuery, location="query")
@blp.response(200, data_of(Colleague, many=True))
def instance_candidates(query, instance_id):
    """People who can stand in at the blocked level. At most 50."""
    return {"data": service.instance_candidates(g.tenant, instance_id, query["q"])}


@blp.post("/instances/<uuid:instance_id>/retry")
@require_permission("approvals", "configure")
@blp.arguments(RetryInput)
@blp.response(200, data_of(InstanceOutput))
def retry(data, instance_id):
    """After fixing the setup. The answer shows whether it is still blocked."""
    instance = service.retry(g.tenant, instance_id, **data)
    return {"data": views.with_open_tasks([instance])[0]}


@blp.post("/tasks/<uuid:task_id>/reassign")
@require_permission("approvals", "configure")
@blp.arguments(ReassignInput)
@blp.response(200, data_of(TaskOutput))
def reassign(data, task_id):
    """Returns the new person's task."""
    return {"data": service.reassign(g.tenant, task_id, **data)}


# ---- workflow setup

@blp.get("/roles")
@require_permission("approvals", "configure")
@blp.arguments(NameQuery, location="query")
@blp.response(200, page_of(RoleName))
def list_roles(query):
    """Role names, to choose approvers. What a role allows stays with Company Admins."""
    return workflows.list_roles(g.tenant, query)


@blp.get("/workflows")
@require_permission("approvals", "view")
@blp.arguments(WorkflowQuery, location="query")
@blp.response(200, page_of(WorkflowOutput))
def list_workflows(query):
    return workflows.list_workflows(g.tenant, query)


@blp.post("/workflows")
@require_permission("approvals", "configure")
@blp.arguments(WorkflowCreate)
@blp.response(201, data_of(WorkflowDetail))
def create_workflow(data):
    """Creates a draft. It has no effect until it is activated."""
    return {"data": workflows.create_workflow(g.tenant, data)}


@blp.get("/workflows/<uuid:workflow_id>")
@require_permission("approvals", "view")
@blp.response(200, data_of(WorkflowDetail))
def get_workflow(workflow_id):
    return {"data": workflows.get_workflow(g.tenant, workflow_id)}


@blp.put("/workflows/<uuid:workflow_id>")
@require_permission("approvals", "configure")
@blp.arguments(WorkflowUpdate)
@blp.response(200, data_of(WorkflowDetail))
def update_workflow(data, workflow_id):
    """Editing a workflow that is or was active returns a new draft with its own ID."""
    return {"data": workflows.update_workflow(g.tenant, workflow_id, data)}


@blp.delete("/workflows/<uuid:workflow_id>")
@require_permission("approvals", "configure")
@blp.response(200, data_of(Done))
def delete_workflow(workflow_id):
    """Drafts only."""
    workflows.delete_draft(g.tenant, workflow_id)
    return DONE


@blp.post("/workflows/<uuid:workflow_id>/activate")
@require_permission("approvals", "configure")
@blp.arguments(RowVersion)
@blp.response(200, data_of(WorkflowDetail))
def activate(data, workflow_id):
    """Replaces the active version of the same workflow."""
    return {"data": workflows.activate(g.tenant, workflow_id, data["row_version"])}


@blp.post("/workflows/<uuid:workflow_id>/deactivate")
@require_permission("approvals", "configure")
@blp.arguments(RowVersion)
@blp.response(200, data_of(WorkflowDetail))
def deactivate(data, workflow_id):
    return {"data": workflows.deactivate(g.tenant, workflow_id, data["row_version"])}


@blp.post("/workflows/<uuid:workflow_id>/preview")
@require_permission("approvals", "view")
@blp.arguments(PreviewInput)
@blp.response(200, data_of(PreviewOutput))
def preview(data, workflow_id):
    """Who would approve an example document. Works for drafts too. Changes nothing."""
    return {"data": workflows.preview(g.tenant, workflow_id, data)}


# ---- cover while away

@blp.get("/colleagues")
@require_company
@blp.arguments(NameQuery, location="query")
@blp.response(200, page_of(Colleague))
def list_colleagues(query):
    """Names to choose from, for people who approve something or set approvals up."""
    return service.colleagues(g.tenant, query)


@blp.get("/delegations")
@require_company
@blp.arguments(DelegationQuery, location="query")
@blp.response(200, page_of(DelegationOutput))
def list_delegations(query):
    return delegations.list_delegations(g.tenant, query)


@blp.post("/delegations")
@require_company
@blp.arguments(DelegationInput)
@blp.response(201, data_of(DelegationOutput))
def create_delegation(data):
    """My approvals in this company go to a colleague between two dates."""
    return {"data": delegations.create_delegation(g.tenant, data)}


@blp.delete("/delegations/<uuid:delegation_id>")
@require_company
@blp.response(200, data_of(Done))
def end_delegation(delegation_id):
    delegations.end_delegation(g.tenant, delegation_id)
    return DONE
