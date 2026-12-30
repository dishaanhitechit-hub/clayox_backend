from marshmallow import Schema, ValidationError, fields, post_dump, validate, validates_schema

from app.common.fields import Text, money
from app.common.schemas import PageQuery
from app.core.approval_engine import service
from app.core.document_engine import registry
from app.core.document_engine.schemas import DocumentProject, Person

TYPES = ("ROLE_IN_PROJECT", "ROLE_IN_COMPANY", "USER", "DEPARTMENT_HEAD", "REPORTING_MANAGER")


# ---- workflows

class ApproverInput(Schema):
    """A place to fill. Several people can fit it, such as two Finance Managers."""

    type = fields.String(required=True, validate=validate.OneOf(TYPES))
    role_id = fields.UUID(load_default=None, allow_none=True)
    user_id = fields.UUID(load_default=None, allow_none=True)
    holder_rule = fields.String(load_default="ANY", validate=validate.OneOf(("ANY", "EVERY")),
                                metadata={"description": "ANY: one of the people who fit is "
                                                         "enough. EVERY: all must approve."})

    @validates_schema(skip_on_field_errors=True)
    def matches_type(self, data, **kwargs):
        for name, needed in (("role_id", data["type"].startswith("ROLE")),
                             ("user_id", data["type"] == "USER")):
            if needed and not data[name]:
                raise ValidationError("This field is required.", name)
            if data[name] and not needed:
                raise ValidationError("Not used with this type.", name)


class LevelInput(Schema):
    name = Text(max_length=100)
    completion = fields.String(load_default="ALL",
                               validate=validate.OneOf(("ALL", "ANY", "MIN_N")))
    min_approvals = fields.Integer(load_default=None, allow_none=True,
                                   validate=validate.Range(1, 50))
    remarks_required = fields.Boolean(load_default=False)
    allow_delegation = fields.Boolean(load_default=True)
    sla_hours = fields.Integer(load_default=None, allow_none=True,
                               validate=validate.Range(1, 8760))
    approvers = fields.List(fields.Nested(ApproverInput), required=True,
                            validate=validate.Length(1, 20))

    @validates_schema(skip_on_field_errors=True)
    def number_fits(self, data, **kwargs):
        number = data["min_approvals"]
        if (data["completion"] == "MIN_N") != (number is not None):
            raise ValidationError("Needed with MIN_N, and only then.", "min_approvals")
        everyone = any(slot["holder_rule"] == "EVERY" for slot in data["approvers"])
        if number and number > len(data["approvers"]) and not everyone:
            raise ValidationError("More than the number of approvers.", "min_approvals")


class RuleInput(Schema):
    """An amount band: min < amount <= max. No max means no upper limit."""

    min_amount = money(required=True)
    max_amount = money(load_default=None, allow_none=True)
    levels = fields.List(fields.Nested(LevelInput), required=True,
                         validate=validate.Length(1, 10))

    @validates_schema(skip_on_field_errors=True)
    def in_order(self, data, **kwargs):
        if data["max_amount"] is not None and data["max_amount"] <= data["min_amount"]:
            raise ValidationError("Must be more than the minimum.", "max_amount")


class WorkflowFields(Schema):
    name = Text(max_length=150, required=True)
    project_id = fields.UUID(load_default=None, allow_none=True)
    department_id = fields.UUID(load_default=None, allow_none=True)
    effective_from = fields.Date(load_default=None, allow_none=True)
    effective_to = fields.Date(load_default=None, allow_none=True)
    minor_change_policy = fields.String(
        load_default="RESTART", validate=validate.OneOf(("RESTART", "CARRY_FORWARD")),
        metadata={"description": "After a return with only minor changes: approve everything "
                                 "again, or keep the levels already approved."})
    rules = fields.List(fields.Nested(RuleInput), required=True, validate=validate.Length(1, 20))

    @validates_schema(skip_on_field_errors=True)
    def dates_in_order(self, data, **kwargs):
        start, end = data["effective_from"], data["effective_to"]
        if start and end and end < start:
            raise ValidationError("The end date is before the start date.", "effective_to")


class WorkflowCreate(WorkflowFields):
    doc_type = Text(max_length=40, required=True)


class RowVersion(Schema):
    row_version = fields.Integer(required=True)


class WorkflowUpdate(WorkflowFields, RowVersion):
    pass


class WorkflowQuery(PageQuery):
    class Meta:
        exclude = ("is_active",)

    doc_type = Text(max_length=40)
    status = fields.String(load_default=None,
                           validate=validate.OneOf(("DRAFT", "ACTIVE", "INACTIVE")))
    project_id = fields.UUID(load_default=None)


class WorkflowOutput(Schema):
    id = fields.UUID()
    family_id = fields.UUID(metadata={"description": "The same for all versions"})
    version = fields.Integer()
    name = fields.String()
    doc_type = fields.String()
    project_id = fields.UUID()
    department_id = fields.UUID()
    status = fields.String()
    effective_from = fields.Date()
    effective_to = fields.Date()
    minor_change_policy = fields.String()
    activated_at = fields.AwareDateTime()
    updated_at = fields.AwareDateTime()
    row_version = fields.Integer()


class ApproverOutput(Schema):
    type = fields.String(attribute="resolver_type")
    role_id = fields.UUID()
    role_name = fields.String(attribute="role.name", dump_default=None)
    user_id = fields.UUID(attribute="member.user_id", dump_default=None)
    user_name = fields.String(attribute="member.user.full_name", dump_default=None)
    holder_rule = fields.String()


class LevelOutput(Schema):
    level_no = fields.Integer()
    name = fields.String()
    completion = fields.String()
    min_approvals = fields.Integer()
    remarks_required = fields.Boolean()
    allow_delegation = fields.Boolean()
    sla_hours = fields.Integer()
    approvers = fields.List(fields.Nested(ApproverOutput))


class RuleOutput(Schema):
    min_amount = money()
    max_amount = money()
    levels = fields.List(fields.Nested(LevelOutput))


class WorkflowDetail(WorkflowOutput):
    rules = fields.List(fields.Nested(RuleOutput))


class PreviewInput(Schema):
    project_id = fields.UUID(required=True)
    department_id = fields.UUID(load_default=None, allow_none=True)
    amount = money(required=True)
    requester_user_id = fields.UUID(load_default=None, allow_none=True)


class PreviewApprover(Person):
    on_behalf_of = fields.Nested(Person, allow_none=True)


class PreviewLevel(Schema):
    level_no = fields.Integer()
    name = fields.String()
    completion = fields.String()
    min_approvals = fields.Integer()
    approvers = fields.List(fields.Nested(PreviewApprover))
    problem = fields.String(metadata={"description": "Why this level could not be approved"})


class PreviewOutput(Schema):
    min_amount = money()
    max_amount = money()
    levels = fields.List(fields.Nested(PreviewLevel))


# ---- choosing people and roles

class NameQuery(PageQuery):
    class Meta:
        exclude = ("is_active",)


class CandidateQuery(Schema):
    q = Text(max_length=100)


class Colleague(Schema):
    id = fields.UUID(attribute="user.id")
    full_name = fields.String(attribute="user.full_name")
    job_title = fields.String()
    department_name = fields.String(attribute="department.name", dump_default=None)


class RoleName(Schema):
    id = fields.UUID()
    name = fields.String()


# ---- tasks

class DecisionInput(Schema):
    revision_no = fields.Integer(required=True, metadata={
        "description": "The document's current_revision that the user has read"})
    remarks = Text(max_length=2000)


class DecisionWithReason(DecisionInput):
    remarks = Text(max_length=2000, required=True)


class ReplyInput(Schema):
    remarks = Text(max_length=2000, required=True)


class ReassignInput(ReplyInput):
    user_id = fields.UUID(required=True)


class DelegateInput(DecisionWithReason):
    user_id = fields.UUID(required=True)


class RetryInput(Schema):
    user_id = fields.UUID(load_default=None, allow_none=True, metadata={
        "description": "Stands in where no approver was found, if the approval had begun"})
    remarks = Text(max_length=2000)

    @validates_schema(skip_on_field_errors=True)
    def reason_for_a_person(self, data, **kwargs):
        if data["user_id"] and not data["remarks"]:
            raise ValidationError("A reason is required.", "remarks")


class InboxQuery(PageQuery):
    class Meta:
        exclude = ("is_active", "q")


class TaskQuery(InboxQuery):
    status = Text(max_length=20)
    document_id = fields.UUID(load_default=None)


class InstanceQuery(InboxQuery):
    status = Text(max_length=20)


class ApprovalDocument(Schema):
    id = fields.UUID()
    company_id = fields.UUID()
    doc_type = fields.String()
    doc_type_label = fields.Function(
        lambda row: registry.get(row.doc_type).label, metadata={"type": "string"})
    doc_number = fields.String()
    title = fields.String()
    project = fields.Nested(DocumentProject)
    amount = fields.Decimal(as_string=True)
    currency = fields.String()
    status = fields.String()
    current_revision = fields.Integer()
    created_by = fields.Nested(Person)

    @post_dump(pass_original=True)
    def hide_content(self, data, original, **kwargs):
        """People who only manage approvals do not see what the document says."""
        if not service.may_view_document(original):
            data["title"] = data["amount"] = None
        return data


class TaskSummary(Schema):
    id = fields.UUID()
    level_no = fields.Integer()
    status = fields.String()
    assignee = fields.Nested(Person)
    on_behalf_of = fields.Nested(Person, allow_none=True)
    remarks = fields.String()
    question = fields.String()
    answer = fields.String()
    assigned_at = fields.AwareDateTime()
    due_at = fields.AwareDateTime()
    acted_at = fields.AwareDateTime()


class TaskOutput(TaskSummary):
    instance_id = fields.UUID()
    document = fields.Nested(ApprovalDocument, attribute="instance.document")
    requester = fields.Nested(Person, attribute="instance.requester")
    cycle_no = fields.Integer(attribute="instance.cycle_no")
    level_name = fields.Function(lambda task: _rules(task)["name"], metadata={"type": "string"})
    level_count = fields.Function(
        lambda task: len(task.instance.workflow_snapshot["levels"]), metadata={"type": "integer"})
    remarks_required = fields.Function(
        lambda task: _rules(task)["remarks_required"], metadata={"type": "boolean"})
    available_actions = fields.Function(service.task_actions, metadata={
        "type": "array", "items": {"type": "string"}, "description": "Show exactly these buttons"})


def _rules(task) -> dict:
    return next(level for level in task.instance.workflow_snapshot["levels"]
                if level["level_no"] == task.level_no)


class Problem(Schema):
    level_no = fields.Integer(allow_none=True)
    reason = fields.String()


class InstanceOutput(Schema):
    id = fields.UUID()
    document = fields.Nested(ApprovalDocument)
    requester = fields.Nested(Person)
    cycle_no = fields.Integer()
    revision_no = fields.Integer()
    status = fields.String()
    current_level = fields.Integer()
    problems = fields.List(fields.Nested(Problem))
    started_at = fields.AwareDateTime()
    finished_at = fields.AwareDateTime()
    waiting_for = fields.List(fields.Nested(TaskSummary), metadata={
        "description": "Open tasks, whose approver can be replaced"})


class CycleLevel(Schema):
    level_no = fields.Integer()
    name = fields.String()
    completion = fields.String()
    min_approvals = fields.Integer()
    status = fields.String()
    started_at = fields.AwareDateTime()
    finished_at = fields.AwareDateTime()
    tasks = fields.List(fields.Nested(TaskSummary))


class HistoryEntry(Schema):
    id = fields.Integer()
    level_no = fields.Integer()
    action = fields.String()
    actor = fields.Nested(Person)
    on_behalf_of = fields.Nested(Person, allow_none=True)
    remarks = fields.String()
    details = fields.Dict()
    acted_at = fields.AwareDateTime()


class CycleOutput(Schema):
    instance_id = fields.UUID()
    cycle_no = fields.Integer()
    revision_no = fields.Integer()
    status = fields.String()
    current_level = fields.Integer()
    workflow_name = fields.String()
    workflow_version = fields.Integer()
    requester = fields.Nested(Person)
    problems = fields.List(fields.Nested(Problem))
    started_at = fields.AwareDateTime()
    finished_at = fields.AwareDateTime()
    levels = fields.List(fields.Nested(CycleLevel))
    entries = fields.List(fields.Nested(HistoryEntry))


class HistoryQuery(Schema):
    document_id = fields.UUID(required=True)


# ---- delegations

class DelegationInput(Schema):
    delegate_user_id = fields.UUID(required=True)
    doc_type = Text(max_length=40)
    project_id = fields.UUID(load_default=None, allow_none=True)
    starts_on = fields.Date(required=True)
    ends_on = fields.Date(required=True)
    reason = Text(max_length=500)

    @validates_schema(skip_on_field_errors=True)
    def dates_in_order(self, data, **kwargs):
        if data["ends_on"] < data["starts_on"]:
            raise ValidationError("The end date is before the start date.", "ends_on")


class DelegationQuery(InboxQuery):
    current = fields.Boolean(load_default=False)
    everyone = fields.Boolean(load_default=False)


class DelegationOutput(Schema):
    id = fields.UUID()
    delegator = fields.Nested(Person)
    delegate = fields.Nested(Person)
    doc_type = fields.String()
    project_id = fields.UUID()
    starts_on = fields.Date()
    ends_on = fields.Date()
    reason = fields.String()
    ended_at = fields.AwareDateTime()
