"""Master data: CC codes, products, categories, units, suppliers"""
import uuid

from alembic import op
import sqlalchemy as sa

revision = '0007_master_data'
down_revision = '0006_approvals'
branch_labels = None
depends_on = None

TABLES = ("cost_centres", "product_categories", "units", "products", "suppliers")
PERMISSIONS = {
    "cost_centres": ("view", "create", "edit"),
    "products": ("create", "edit", "configure"),
    "suppliers": ("view", "create", "edit", "configure"),
}


def upgrade():
    op.create_table('product_categories',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('row_version', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_product_categories_company_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_product_categories')),
    sa.UniqueConstraint('company_id', 'id', name=op.f('uq_product_categories_company_id_id')),
    sa.UniqueConstraint('company_id', 'name', name=op.f('uq_product_categories_company_id_name'))
    )
    op.create_table('suppliers',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('code', sa.String(length=30), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('gstin', sa.String(length=15), nullable=True),
    sa.Column('pan', sa.String(length=10), nullable=True),
    sa.Column('state_code', sa.String(length=2), nullable=True),
    sa.Column('address', sa.Text(), nullable=True),
    sa.Column('contact_person', sa.String(length=150), nullable=True),
    sa.Column('email', sa.String(length=254), nullable=True),
    sa.Column('phone', sa.String(length=20), nullable=True),
    sa.Column('payment_terms', sa.String(length=500), nullable=True),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('bank_account_holder', sa.String(length=150), nullable=True),
    sa.Column('bank_name', sa.String(length=150), nullable=True),
    sa.Column('bank_branch', sa.String(length=150), nullable=True),
    sa.Column('bank_ifsc', sa.String(length=11), nullable=True),
    sa.Column('bank_account_encrypted', sa.Text(), nullable=True),
    sa.Column('bank_account_last4', sa.String(length=4), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('row_version', sa.Integer(), nullable=False),
    sa.CheckConstraint('(bank_account_encrypted IS NULL) = (bank_account_last4 IS NULL)', name=op.f('ck_suppliers_bank')),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_suppliers_company_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_suppliers')),
    sa.UniqueConstraint('company_id', 'code', name=op.f('uq_suppliers_company_id_code')),
    sa.UniqueConstraint('company_id', 'gstin', name=op.f('uq_suppliers_company_id_gstin')),
    sa.UniqueConstraint('company_id', 'id', name=op.f('uq_suppliers_company_id_id'))
    )
    op.create_table('units',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('code', sa.String(length=10), nullable=False),
    sa.Column('name', sa.String(length=50), nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('row_version', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_units_company_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_units')),
    sa.UniqueConstraint('company_id', 'code', name=op.f('uq_units_company_id_code')),
    sa.UniqueConstraint('company_id', 'id', name=op.f('uq_units_company_id_id'))
    )
    op.create_table('cost_centres',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=True),
    sa.Column('code', sa.String(length=30), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('budget', sa.Numeric(precision=18, scale=2), nullable=True),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('row_version', sa.Integer(), nullable=False),
    sa.CheckConstraint('budget >= 0', name=op.f('ck_cost_centres_budget')),
    sa.ForeignKeyConstraint(['company_id', 'project_id'], ['projects.company_id', 'projects.id'], name=op.f('fk_cost_centres_company_id_project_id')),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_cost_centres_company_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_cost_centres')),
    sa.UniqueConstraint('company_id', 'code', name=op.f('uq_cost_centres_company_id_code')),
    sa.UniqueConstraint('company_id', 'id', name=op.f('uq_cost_centres_company_id_id'))
    )
    op.create_index(op.f('ix_cost_centres_project_id'), 'cost_centres', ['project_id'], unique=False)
    op.create_table('products',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('code', sa.String(length=30), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('category_id', sa.Uuid(), nullable=False),
    sa.Column('unit_id', sa.Uuid(), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('specifications', sa.Text(), nullable=True),
    sa.Column('hsn_code', sa.String(length=8), nullable=True),
    sa.Column('gst_rate', sa.Numeric(precision=5, scale=2), nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('row_version', sa.Integer(), nullable=False),
    sa.CheckConstraint('gst_rate BETWEEN 0 AND 100', name=op.f('ck_products_gst_rate')),
    sa.ForeignKeyConstraint(['company_id', 'category_id'], ['product_categories.company_id', 'product_categories.id'], name=op.f('fk_products_company_id_category_id')),
    sa.ForeignKeyConstraint(['company_id', 'unit_id'], ['units.company_id', 'units.id'], name=op.f('fk_products_company_id_unit_id')),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_products_company_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_products')),
    sa.UniqueConstraint('company_id', 'code', name=op.f('uq_products_company_id_code')),
    sa.UniqueConstraint('company_id', 'id', name=op.f('uq_products_company_id_id'))
    )
    op.create_index(op.f('ix_products_category_id'), 'products', ['category_id'], unique=False)
    op.create_index(op.f('ix_products_unit_id'), 'products', ['unit_id'], unique=False)

    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY company_isolation ON {table} "
                   "USING (company_in_scope(company_id))")
    permissions = sa.table("permissions", sa.column("id", sa.Uuid()),
                           sa.column("module", sa.String()), sa.column("action", sa.String()))
    op.bulk_insert(permissions, [
        {"id": uuid.uuid4(), "module": module, "action": action}
        for module, actions in PERMISSIONS.items() for action in actions
    ])


def downgrade():
    modules = ", ".join(f"'{module}'" for module in PERMISSIONS)
    op.execute("DELETE FROM role_permissions USING permissions p "
               f"WHERE p.id = permission_id AND p.module IN ({modules})")
    op.execute(f"DELETE FROM permissions WHERE module IN ({modules})")
    op.drop_index(op.f('ix_products_unit_id'), table_name='products')
    op.drop_index(op.f('ix_products_category_id'), table_name='products')
    op.drop_table('products')
    op.drop_index(op.f('ix_cost_centres_project_id'), table_name='cost_centres')
    op.drop_table('cost_centres')
    op.drop_table('units')
    op.drop_table('suppliers')
    op.drop_table('product_categories')
