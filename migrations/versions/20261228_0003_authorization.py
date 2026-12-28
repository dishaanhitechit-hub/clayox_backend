"""Authorization: permissions, roles and row-level company isolation"""
import uuid

import sqlalchemy as sa
from alembic import op
from flask import current_app

revision = '0003_authorization'
down_revision = '0002_administration'
branch_labels = None
depends_on = None

PERMISSIONS = {
    "users": ("view", "create", "edit"),
    "departments": ("create", "edit"),
    "projects": ("view", "edit", "configure"),
}
COMPANY_TABLES = (
    "projects", "departments", "company_memberships", "project_memberships",
    "roles", "role_assignments",
)
# Rows without a company, such as sign-ins, belong to nobody's private data.
OPTIONAL_COMPANY_TABLES = ("audit_logs", "outbox_events")


def _enable_isolation():
    """The app says which companies a request may touch (see tenant_management/scope.py).
    With no setting, nothing is visible. The owner role, used by migrations, is exempt."""
    op.execute("""
        CREATE FUNCTION company_in_scope(company uuid) RETURNS boolean
        LANGUAGE sql STABLE AS $$
            SELECT current_setting('app.company_ids', true) = '*'
                OR company::text = ANY (
                    string_to_array(current_setting('app.company_ids', true), ','))
        $$
    """)
    op.execute("""
        CREATE FUNCTION scope_user() RETURNS uuid
        LANGUAGE sql STABLE AS $$
            SELECT NULLIF(current_setting('app.user_id', true), '')::uuid
        $$
    """)
    rules = {table: "company_in_scope(company_id)" for table in COMPANY_TABLES}
    rules |= {table: "company_id IS NULL OR company_in_scope(company_id)"
              for table in OPTIONAL_COMPANY_TABLES}
    rules["companies"] = "company_in_scope(id)"
    rules["role_permissions"] = (
        "EXISTS (SELECT FROM roles WHERE roles.id = role_permissions.role_id)"
    )
    for table, rule in rules.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY company_isolation ON {table} USING ({rule})")
    # Before a company is chosen, people can find the companies they belong to.
    op.execute("CREATE POLICY own_memberships ON company_memberships FOR SELECT "
               "USING (user_id = scope_user())")
    op.execute("CREATE POLICY own_companies ON companies FOR SELECT USING (id IN ("
               "SELECT company_id FROM company_memberships WHERE user_id = scope_user()))")


def _disable_isolation():
    op.execute("DROP POLICY own_companies ON companies")
    op.execute("DROP POLICY own_memberships ON company_memberships")
    for table in ("role_permissions", "companies", *COMPANY_TABLES, *OPTIONAL_COMPANY_TABLES):
        op.execute(f"DROP POLICY company_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP FUNCTION scope_user()")
    op.execute("DROP FUNCTION company_in_scope(uuid)")


def upgrade():
    op.create_table('permissions',
    sa.Column('module', sa.String(length=50), nullable=False),
    sa.Column('action', sa.String(length=20), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_permissions')),
    sa.UniqueConstraint('module', 'action', name=op.f('uq_permissions_module_action'))
    )
    op.create_table('roles',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('description', sa.String(length=500), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('row_version', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_roles_company_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_roles')),
    sa.UniqueConstraint('company_id', 'id', name=op.f('uq_roles_company_id_id')),
    sa.UniqueConstraint('company_id', 'name', name=op.f('uq_roles_company_id_name'))
    )
    op.create_table('role_permissions',
    sa.Column('role_id', sa.Uuid(), nullable=False),
    sa.Column('permission_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['permission_id'], ['permissions.id'], name=op.f('fk_role_permissions_permission_id')),
    sa.ForeignKeyConstraint(['role_id'], ['roles.id'], name=op.f('fk_role_permissions_role_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('role_id', 'permission_id', name=op.f('pk_role_permissions'))
    )
    op.create_index(op.f('ix_role_permissions_permission_id'), 'role_permissions', ['permission_id'], unique=False)
    op.create_table('role_assignments',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('membership_id', sa.Uuid(), nullable=False),
    sa.Column('role_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['company_id', 'membership_id'], ['company_memberships.company_id', 'company_memberships.id'], name=op.f('fk_role_assignments_company_id_membership_id')),
    sa.ForeignKeyConstraint(['company_id', 'role_id'], ['roles.company_id', 'roles.id'], name=op.f('fk_role_assignments_company_id_role_id')),
    sa.ForeignKeyConstraint(['project_id', 'membership_id'], ['project_memberships.project_id', 'project_memberships.membership_id'], name=op.f('fk_role_assignments_project_id_membership_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_role_assignments')),
    sa.UniqueConstraint('membership_id', 'role_id', 'project_id', name=op.f('uq_role_assignments_membership_id_role_id_project_id'), postgresql_nulls_not_distinct=True)
    )
    op.create_index(op.f('ix_role_assignments_project_id'), 'role_assignments', ['project_id'], unique=False)
    op.create_index(op.f('ix_role_assignments_role_id'), 'role_assignments', ['role_id'], unique=False)

    permissions = sa.table("permissions", sa.column("id", sa.Uuid()),
                           sa.column("module", sa.String()), sa.column("action", sa.String()))
    op.bulk_insert(permissions, [
        {"id": uuid.uuid4(), "module": module, "action": action}
        for module, actions in PERMISSIONS.items() for action in actions
    ])
    role = current_app.config["APP_DB_ROLE"]
    if role:
        role = op.get_bind().dialect.identifier_preparer.quote(role)
        op.execute(f"REVOKE INSERT, UPDATE, DELETE ON permissions FROM {role}")
    _enable_isolation()


def downgrade():
    _disable_isolation()
    op.drop_index(op.f('ix_role_assignments_role_id'), table_name='role_assignments')
    op.drop_index(op.f('ix_role_assignments_project_id'), table_name='role_assignments')
    op.drop_table('role_assignments')
    op.drop_index(op.f('ix_role_permissions_permission_id'), table_name='role_permissions')
    op.drop_table('role_permissions')
    op.drop_table('roles')
    op.drop_table('permissions')
