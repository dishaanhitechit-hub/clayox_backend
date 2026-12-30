"""Approval Engine: workflows, approvals, tasks, history, delegations"""
import uuid

from alembic import op
from flask import current_app
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0006_approvals'
down_revision = '0005_session_confirmation'
branch_labels = None
depends_on = None

TABLES = (
    "approval_workflows", "approval_workflow_rules", "approval_levels",
    "approval_level_assignees", "approval_instances", "approval_instance_levels",
    "approval_tasks", "approval_history", "approval_delegations",
)
PERMISSIONS = ("view", "configure")


def upgrade():
    op.create_table('approval_delegations',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('delegator_id', sa.Uuid(), nullable=False),
    sa.Column('delegate_id', sa.Uuid(), nullable=False),
    sa.Column('doc_type', sa.String(length=40), nullable=True),
    sa.Column('project_id', sa.Uuid(), nullable=True),
    sa.Column('starts_on', sa.Date(), nullable=False),
    sa.Column('ends_on', sa.Date(), nullable=False),
    sa.Column('reason', sa.String(length=500), nullable=True),
    sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('ended_by_id', sa.Uuid(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('delegate_id <> delegator_id', name=op.f('ck_approval_delegations_not_self')),
    sa.CheckConstraint('ends_on >= starts_on', name=op.f('ck_approval_delegations_dates')),
    sa.ForeignKeyConstraint(['company_id', 'delegate_id'], ['company_memberships.company_id', 'company_memberships.user_id'], name=op.f('fk_approval_delegations_company_id_delegate_id')),
    sa.ForeignKeyConstraint(['company_id', 'delegator_id'], ['company_memberships.company_id', 'company_memberships.user_id'], name=op.f('fk_approval_delegations_company_id_delegator_id')),
    sa.ForeignKeyConstraint(['company_id', 'project_id'], ['projects.company_id', 'projects.id'], name=op.f('fk_approval_delegations_company_id_project_id')),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_approval_delegations_company_id')),
    sa.ForeignKeyConstraint(['ended_by_id'], ['users.id'], name=op.f('fk_approval_delegations_ended_by_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_approval_delegations'))
    )
    op.create_index(op.f('ix_approval_delegations_company_id_delegate_id'), 'approval_delegations', ['company_id', 'delegate_id'], unique=False)
    op.create_index(op.f('ix_approval_delegations_company_id_delegator_id'), 'approval_delegations', ['company_id', 'delegator_id'], unique=False)
    op.create_index(op.f('ix_approval_delegations_project_id'), 'approval_delegations', ['project_id'], unique=False)
    op.create_table('approval_workflows',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('family_id', sa.Uuid(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=150), nullable=False),
    sa.Column('doc_type', sa.String(length=40), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=True),
    sa.Column('department_id', sa.Uuid(), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('effective_from', sa.Date(), nullable=True),
    sa.Column('effective_to', sa.Date(), nullable=True),
    sa.Column('minor_change_policy', sa.String(length=20), nullable=False),
    sa.Column('created_by_id', sa.Uuid(), nullable=False),
    sa.Column('activated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('row_version', sa.Integer(), nullable=False),
    sa.CheckConstraint("minor_change_policy IN ('RESTART', 'CARRY_FORWARD')", name=op.f('ck_approval_workflows_minor_change_policy')),
    sa.CheckConstraint("status IN ('DRAFT', 'ACTIVE', 'INACTIVE')", name=op.f('ck_approval_workflows_status')),
    sa.CheckConstraint('effective_to >= effective_from', name=op.f('ck_approval_workflows_dates')),
    sa.ForeignKeyConstraint(['company_id', 'department_id'], ['departments.company_id', 'departments.id'], name=op.f('fk_approval_workflows_company_id_department_id')),
    sa.ForeignKeyConstraint(['company_id', 'project_id'], ['projects.company_id', 'projects.id'], name=op.f('fk_approval_workflows_company_id_project_id')),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_approval_workflows_company_id')),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name=op.f('fk_approval_workflows_created_by_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_approval_workflows')),
    sa.UniqueConstraint('company_id', 'id', name=op.f('uq_approval_workflows_company_id_id')),
    sa.UniqueConstraint('family_id', 'version', name=op.f('uq_approval_workflows_family_id_version'))
    )
    op.create_index(op.f('ix_approval_workflows_company_id_doc_type_status'), 'approval_workflows', ['company_id', 'doc_type', 'status'], unique=False)
    op.create_index(op.f('ix_approval_workflows_department_id'), 'approval_workflows', ['department_id'], unique=False)
    op.create_index(op.f('ix_approval_workflows_project_id'), 'approval_workflows', ['project_id'], unique=False)
    op.create_index('uq_approval_workflows_draft', 'approval_workflows', ['family_id'], unique=True, postgresql_where=sa.text("status = 'DRAFT'"))
    op.create_table('approval_instances',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('document_id', sa.Uuid(), nullable=False),
    sa.Column('cycle_no', sa.Integer(), nullable=False),
    sa.Column('revision_no', sa.Integer(), nullable=False),
    sa.Column('amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('department_id', sa.Uuid(), nullable=True),
    sa.Column('requester_id', sa.Uuid(), nullable=False),
    sa.Column('workflow_id', sa.Uuid(), nullable=True),
    sa.Column('workflow_snapshot', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('current_level', sa.Integer(), nullable=True),
    sa.Column('problems', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("status IN ('PENDING', 'CONFIG_ERROR', 'APPROVED', 'REJECTED', 'RETURNED', 'CANCELLED')", name=op.f('ck_approval_instances_status')),
    sa.ForeignKeyConstraint(['company_id', 'document_id'], ['documents.company_id', 'documents.id'], name=op.f('fk_approval_instances_company_id_document_id')),
    sa.ForeignKeyConstraint(['company_id', 'workflow_id'], ['approval_workflows.company_id', 'approval_workflows.id'], name=op.f('fk_approval_instances_company_id_workflow_id')),
    sa.ForeignKeyConstraint(['requester_id'], ['users.id'], name=op.f('fk_approval_instances_requester_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_approval_instances')),
    sa.UniqueConstraint('company_id', 'id', name=op.f('uq_approval_instances_company_id_id')),
    sa.UniqueConstraint('document_id', 'cycle_no', name=op.f('uq_approval_instances_document_id_cycle_no'))
    )
    op.create_index(op.f('ix_approval_instances_company_id_status'), 'approval_instances', ['company_id', 'status'], unique=False)
    op.create_index(op.f('ix_approval_instances_requester_id'), 'approval_instances', ['requester_id'], unique=False)
    op.create_index(op.f('ix_approval_instances_workflow_id'), 'approval_instances', ['workflow_id'], unique=False)
    op.create_index('uq_approval_instances_open', 'approval_instances', ['document_id'], unique=True, postgresql_where=sa.text("status IN ('PENDING', 'CONFIG_ERROR')"))
    op.create_table('approval_workflow_rules',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('workflow_id', sa.Uuid(), nullable=False),
    sa.Column('min_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('max_amount', sa.Numeric(precision=18, scale=2), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint('max_amount > min_amount', name=op.f('ck_approval_workflow_rules_band')),
    sa.CheckConstraint('min_amount >= 0', name=op.f('ck_approval_workflow_rules_min_amount')),
    sa.ForeignKeyConstraint(['company_id', 'workflow_id'], ['approval_workflows.company_id', 'approval_workflows.id'], name=op.f('fk_approval_workflow_rules_company_id_workflow_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_approval_workflow_rules')),
    sa.UniqueConstraint('company_id', 'id', name=op.f('uq_approval_workflow_rules_company_id_id'))
    )
    op.create_index(op.f('ix_approval_workflow_rules_workflow_id'), 'approval_workflow_rules', ['workflow_id'], unique=False)
    op.create_table('approval_instance_levels',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('instance_id', sa.Uuid(), nullable=False),
    sa.Column('level_no', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('unit_count', sa.Integer(), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("status IN ('WAITING', 'ACTIVE', 'COMPLETED', 'CARRIED_FORWARD', 'STOPPED')", name=op.f('ck_approval_instance_levels_status')),
    sa.ForeignKeyConstraint(['company_id', 'instance_id'], ['approval_instances.company_id', 'approval_instances.id'], name=op.f('fk_approval_instance_levels_company_id_instance_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_approval_instance_levels')),
    sa.UniqueConstraint('instance_id', 'level_no', name=op.f('uq_approval_instance_levels_instance_id_level_no'))
    )
    op.create_table('approval_levels',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('rule_id', sa.Uuid(), nullable=False),
    sa.Column('level_no', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=True),
    sa.Column('completion', sa.String(length=10), nullable=False),
    sa.Column('min_approvals', sa.Integer(), nullable=True),
    sa.Column('remarks_required', sa.Boolean(), nullable=False),
    sa.Column('allow_delegation', sa.Boolean(), nullable=False),
    sa.Column('sla_hours', sa.Integer(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("(completion = 'MIN_N') = (min_approvals IS NOT NULL)", name=op.f('ck_approval_levels_min_approvals_when_needed')),
    sa.CheckConstraint("completion IN ('ALL', 'ANY', 'MIN_N')", name=op.f('ck_approval_levels_completion')),
    sa.CheckConstraint('min_approvals > 0', name=op.f('ck_approval_levels_min_approvals')),
    sa.CheckConstraint('sla_hours > 0', name=op.f('ck_approval_levels_sla_hours')),
    sa.ForeignKeyConstraint(['company_id', 'rule_id'], ['approval_workflow_rules.company_id', 'approval_workflow_rules.id'], name=op.f('fk_approval_levels_company_id_rule_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_approval_levels')),
    sa.UniqueConstraint('company_id', 'id', name=op.f('uq_approval_levels_company_id_id')),
    sa.UniqueConstraint('rule_id', 'level_no', name=op.f('uq_approval_levels_rule_id_level_no'))
    )
    op.create_table('approval_tasks',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('instance_id', sa.Uuid(), nullable=False),
    sa.Column('level_no', sa.Integer(), nullable=False),
    sa.Column('units', sa.ARRAY(sa.Integer()), nullable=False),
    sa.Column('assignee_id', sa.Uuid(), nullable=False),
    sa.Column('on_behalf_of_id', sa.Uuid(), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('remarks', sa.Text(), nullable=True),
    sa.Column('question', sa.Text(), nullable=True),
    sa.Column('answer', sa.Text(), nullable=True),
    sa.Column('assigned_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('due_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('acted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("status IN ('PENDING', 'WAITING_REPLY', 'APPROVED', 'REJECTED', 'RETURNED', 'DELEGATED', 'REASSIGNED', 'CLOSED')", name=op.f('ck_approval_tasks_status')),
    sa.ForeignKeyConstraint(['assignee_id'], ['users.id'], name=op.f('fk_approval_tasks_assignee_id')),
    sa.ForeignKeyConstraint(['company_id', 'instance_id'], ['approval_instances.company_id', 'approval_instances.id'], name=op.f('fk_approval_tasks_company_id_instance_id')),
    sa.ForeignKeyConstraint(['on_behalf_of_id'], ['users.id'], name=op.f('fk_approval_tasks_on_behalf_of_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_approval_tasks')),
    sa.UniqueConstraint('company_id', 'id', name=op.f('uq_approval_tasks_company_id_id'))
    )
    op.create_index(op.f('ix_approval_tasks_assignee_id_status'), 'approval_tasks', ['assignee_id', 'status'], unique=False)
    op.create_index(op.f('ix_approval_tasks_instance_id_level_no'), 'approval_tasks', ['instance_id', 'level_no'], unique=False)
    op.create_index('uq_approval_tasks_open', 'approval_tasks', ['instance_id', 'assignee_id'], unique=True, postgresql_where=sa.text("status IN ('PENDING', 'WAITING_REPLY')"))
    op.create_table('approval_history',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=True), nullable=False),
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('instance_id', sa.Uuid(), nullable=False),
    sa.Column('document_id', sa.Uuid(), nullable=False),
    sa.Column('cycle_no', sa.Integer(), nullable=False),
    sa.Column('revision_no', sa.Integer(), nullable=False),
    sa.Column('level_no', sa.Integer(), nullable=True),
    sa.Column('task_id', sa.Uuid(), nullable=True),
    sa.Column('action', sa.String(length=40), nullable=False),
    sa.Column('actor_id', sa.Uuid(), nullable=False),
    sa.Column('on_behalf_of_id', sa.Uuid(), nullable=True),
    sa.Column('remarks', sa.Text(), nullable=True),
    sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('correlation_id', sa.Uuid(), nullable=True),
    sa.Column('acted_at', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
    sa.ForeignKeyConstraint(['actor_id'], ['users.id'], name=op.f('fk_approval_history_actor_id')),
    sa.ForeignKeyConstraint(['company_id', 'instance_id'], ['approval_instances.company_id', 'approval_instances.id'], name=op.f('fk_approval_history_company_id_instance_id')),
    sa.ForeignKeyConstraint(['company_id', 'task_id'], ['approval_tasks.company_id', 'approval_tasks.id'], name=op.f('fk_approval_history_company_id_task_id')),
    sa.ForeignKeyConstraint(['on_behalf_of_id'], ['users.id'], name=op.f('fk_approval_history_on_behalf_of_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_approval_history'))
    )
    op.create_index(op.f('ix_approval_history_instance_id_id'), 'approval_history', ['instance_id', 'id'], unique=False)
    op.create_table('approval_level_assignees',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('level_id', sa.Uuid(), nullable=False),
    sa.Column('slot_no', sa.Integer(), nullable=False),
    sa.Column('resolver_type', sa.String(length=30), nullable=False),
    sa.Column('role_id', sa.Uuid(), nullable=True),
    sa.Column('membership_id', sa.Uuid(), nullable=True),
    sa.Column('holder_rule', sa.String(length=10), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("(resolver_type = 'USER') = (membership_id IS NOT NULL)", name=op.f('ck_approval_level_assignees_member')),
    sa.CheckConstraint("(resolver_type IN ('ROLE_IN_PROJECT', 'ROLE_IN_COMPANY')) = (role_id IS NOT NULL)", name=op.f('ck_approval_level_assignees_role')),
    sa.CheckConstraint("holder_rule IN ('ANY', 'EVERY')", name=op.f('ck_approval_level_assignees_holder_rule')),
    sa.CheckConstraint("resolver_type IN ('ROLE_IN_PROJECT', 'ROLE_IN_COMPANY', 'USER', 'DEPARTMENT_HEAD', 'REPORTING_MANAGER')", name=op.f('ck_approval_level_assignees_resolver_type')),
    sa.ForeignKeyConstraint(['company_id', 'level_id'], ['approval_levels.company_id', 'approval_levels.id'], name=op.f('fk_approval_level_assignees_company_id_level_id')),
    sa.ForeignKeyConstraint(['company_id', 'membership_id'], ['company_memberships.company_id', 'company_memberships.id'], name=op.f('fk_approval_level_assignees_company_id_membership_id')),
    sa.ForeignKeyConstraint(['company_id', 'role_id'], ['roles.company_id', 'roles.id'], name=op.f('fk_approval_level_assignees_company_id_role_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_approval_level_assignees')),
    sa.UniqueConstraint('level_id', 'slot_no', name=op.f('uq_approval_level_assignees_level_id_slot_no'))
    )
    op.create_index(op.f('ix_approval_level_assignees_membership_id'), 'approval_level_assignees', ['membership_id'], unique=False)
    op.create_index(op.f('ix_approval_level_assignees_role_id'), 'approval_level_assignees', ['role_id'], unique=False)

    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY company_isolation ON {table} "
                   "USING (company_in_scope(company_id))")
    op.execute("CREATE TRIGGER approval_history_append_only "
               "BEFORE UPDATE OR DELETE OR TRUNCATE ON approval_history "
               "FOR EACH STATEMENT EXECUTE FUNCTION refuse_history_change()")
    role = current_app.config["APP_DB_ROLE"]
    if role:
        role = op.get_bind().dialect.identifier_preparer.quote(role)
        op.execute(f"REVOKE UPDATE, DELETE ON approval_history FROM {role}")
    permissions = sa.table("permissions", sa.column("id", sa.Uuid()),
                           sa.column("module", sa.String()), sa.column("action", sa.String()))
    op.bulk_insert(permissions, [
        {"id": uuid.uuid4(), "module": "approvals", "action": action} for action in PERMISSIONS
    ])


def downgrade():
    op.execute("DELETE FROM role_permissions USING permissions p "
               "WHERE p.id = permission_id AND p.module = 'approvals'")
    op.execute("DELETE FROM permissions WHERE module = 'approvals'")
    op.drop_index(op.f('ix_approval_level_assignees_role_id'), table_name='approval_level_assignees')
    op.drop_index(op.f('ix_approval_level_assignees_membership_id'), table_name='approval_level_assignees')
    op.drop_table('approval_level_assignees')
    op.drop_index(op.f('ix_approval_history_instance_id_id'), table_name='approval_history')
    op.drop_table('approval_history')
    op.drop_index('uq_approval_tasks_open', table_name='approval_tasks', postgresql_where=sa.text("status IN ('PENDING', 'WAITING_REPLY')"))
    op.drop_index(op.f('ix_approval_tasks_instance_id_level_no'), table_name='approval_tasks')
    op.drop_index(op.f('ix_approval_tasks_assignee_id_status'), table_name='approval_tasks')
    op.drop_table('approval_tasks')
    op.drop_table('approval_levels')
    op.drop_table('approval_instance_levels')
    op.drop_index(op.f('ix_approval_workflow_rules_workflow_id'), table_name='approval_workflow_rules')
    op.drop_table('approval_workflow_rules')
    op.drop_index('uq_approval_instances_open', table_name='approval_instances', postgresql_where=sa.text("status IN ('PENDING', 'CONFIG_ERROR')"))
    op.drop_index(op.f('ix_approval_instances_workflow_id'), table_name='approval_instances')
    op.drop_index(op.f('ix_approval_instances_requester_id'), table_name='approval_instances')
    op.drop_index(op.f('ix_approval_instances_company_id_status'), table_name='approval_instances')
    op.drop_table('approval_instances')
    op.drop_index('uq_approval_workflows_draft', table_name='approval_workflows', postgresql_where=sa.text("status = 'DRAFT'"))
    op.drop_index(op.f('ix_approval_workflows_project_id'), table_name='approval_workflows')
    op.drop_index(op.f('ix_approval_workflows_department_id'), table_name='approval_workflows')
    op.drop_index(op.f('ix_approval_workflows_company_id_doc_type_status'), table_name='approval_workflows')
    op.drop_table('approval_workflows')
    op.drop_index(op.f('ix_approval_delegations_project_id'), table_name='approval_delegations')
    op.drop_index(op.f('ix_approval_delegations_company_id_delegator_id'), table_name='approval_delegations')
    op.drop_index(op.f('ix_approval_delegations_company_id_delegate_id'), table_name='approval_delegations')
    op.drop_table('approval_delegations')
