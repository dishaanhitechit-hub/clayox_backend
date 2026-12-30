"""Procurement: requisitions, purchase orders, allocations, idempotency keys"""
import uuid

from alembic import op
import sqlalchemy as sa

revision = '0008_procurement'
down_revision = '0007_master_data'
branch_labels = None
depends_on = None

TABLES = ("requisitions", "requisition_items", "purchase_orders", "purchase_order_items",
          "requisition_allocations", "idempotency_keys")
SHARED = ("view", "create", "edit", "submit", "approve", "reject", "return", "cancel")
PERMISSIONS = {"requisitions": SHARED, "purchase_orders": (*SHARED, "issue")}


def upgrade():
    op.create_table('idempotency_keys',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('operation', sa.String(length=50), nullable=False),
    sa.Column('key', sa.String(length=100), nullable=False),
    sa.Column('request_hash', sa.String(length=64), nullable=False),
    sa.Column('result_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_idempotency_keys_company_id')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_idempotency_keys_user_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_idempotency_keys')),
    sa.UniqueConstraint('company_id', 'user_id', 'operation', 'key', name=op.f('uq_idempotency_keys_company_id_user_id_operation_key'))
    )
    op.create_table('purchase_orders',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('order_date', sa.Date(), nullable=False),
    sa.Column('supplier_id', sa.Uuid(), nullable=False),
    sa.Column('supplier_state', sa.String(length=2), nullable=False),
    sa.Column('place_of_supply', sa.String(length=2), nullable=False),
    sa.Column('payment_terms', sa.String(length=500), nullable=True),
    sa.Column('delivery_terms', sa.String(length=500), nullable=True),
    sa.Column('delivery_address', sa.String(length=500), nullable=True),
    sa.Column('expected_delivery', sa.Date(), nullable=True),
    sa.Column('remarks', sa.Text(), nullable=True),
    sa.Column('issued_revision_no', sa.Integer(), nullable=True),
    sa.Column('issued_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['company_id', 'id'], ['documents.company_id', 'documents.id'], name=op.f('fk_purchase_orders_company_id_id')),
    sa.ForeignKeyConstraint(['company_id', 'supplier_id'], ['suppliers.company_id', 'suppliers.id'], name=op.f('fk_purchase_orders_company_id_supplier_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_purchase_orders')),
    sa.UniqueConstraint('company_id', 'id', name=op.f('uq_purchase_orders_company_id_id'))
    )
    op.create_index(op.f('ix_purchase_orders_supplier_id'), 'purchase_orders', ['supplier_id'], unique=False)
    op.create_table('requisitions',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('requisition_date', sa.Date(), nullable=False),
    sa.Column('required_date', sa.Date(), nullable=True),
    sa.Column('cost_centre_id', sa.Uuid(), nullable=True),
    sa.Column('priority', sa.String(length=10), nullable=False),
    sa.Column('purpose', sa.String(length=500), nullable=True),
    sa.Column('remarks', sa.Text(), nullable=True),
    sa.CheckConstraint("priority IN ('LOW', 'NORMAL', 'HIGH', 'URGENT')", name=op.f('ck_requisitions_priority')),
    sa.ForeignKeyConstraint(['company_id', 'cost_centre_id'], ['cost_centres.company_id', 'cost_centres.id'], name=op.f('fk_requisitions_company_id_cost_centre_id')),
    sa.ForeignKeyConstraint(['company_id', 'id'], ['documents.company_id', 'documents.id'], name=op.f('fk_requisitions_company_id_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_requisitions')),
    sa.UniqueConstraint('company_id', 'id', name=op.f('uq_requisitions_company_id_id'))
    )
    op.create_index(op.f('ix_requisitions_cost_centre_id'), 'requisitions', ['cost_centre_id'], unique=False)
    op.create_table('purchase_order_items',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('purchase_order_id', sa.Uuid(), nullable=False),
    sa.Column('line_no', sa.Integer(), nullable=False),
    sa.Column('product_id', sa.Uuid(), nullable=False),
    sa.Column('description', sa.String(length=500), nullable=True),
    sa.Column('specification', sa.Text(), nullable=True),
    sa.Column('unit_id', sa.Uuid(), nullable=False),
    sa.Column('quantity', sa.Numeric(precision=18, scale=3), nullable=False),
    sa.Column('issued_quantity', sa.Numeric(precision=18, scale=3), nullable=True),
    sa.Column('unit_price', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('discount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('gst_rate', sa.Numeric(precision=5, scale=2), nullable=False),
    sa.Column('taxable', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('cgst', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('sgst', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('igst', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('total', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint('discount >= 0 AND taxable >= 0', name=op.f('ck_purchase_order_items_discount')),
    sa.CheckConstraint('quantity > 0 OR (quantity = 0 AND issued_quantity IS NOT NULL)', name=op.f('ck_purchase_order_items_quantity')),
    sa.CheckConstraint('unit_price >= 0', name=op.f('ck_purchase_order_items_unit_price')),
    sa.ForeignKeyConstraint(['company_id', 'product_id'], ['products.company_id', 'products.id'], name=op.f('fk_purchase_order_items_company_id_product_id')),
    sa.ForeignKeyConstraint(['company_id', 'purchase_order_id'], ['purchase_orders.company_id', 'purchase_orders.id'], name=op.f('fk_purchase_order_items_company_id_purchase_order_id')),
    sa.ForeignKeyConstraint(['company_id', 'unit_id'], ['units.company_id', 'units.id'], name=op.f('fk_purchase_order_items_company_id_unit_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_purchase_order_items')),
    sa.UniqueConstraint('company_id', 'id', name=op.f('uq_purchase_order_items_company_id_id'))
    )
    op.create_index(op.f('ix_purchase_order_items_product_id'), 'purchase_order_items', ['product_id'], unique=False)
    op.create_index(op.f('ix_purchase_order_items_purchase_order_id'), 'purchase_order_items', ['purchase_order_id'], unique=False)
    op.create_table('requisition_items',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('requisition_id', sa.Uuid(), nullable=False),
    sa.Column('line_no', sa.Integer(), nullable=False),
    sa.Column('product_id', sa.Uuid(), nullable=False),
    sa.Column('description', sa.String(length=500), nullable=True),
    sa.Column('specification', sa.Text(), nullable=True),
    sa.Column('quantity', sa.Numeric(precision=18, scale=3), nullable=False),
    sa.Column('unit_id', sa.Uuid(), nullable=False),
    sa.Column('est_unit_price', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('tax_rate', sa.Numeric(precision=5, scale=2), nullable=False),
    sa.Column('subtotal', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('tax_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('total', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint('est_unit_price >= 0', name=op.f('ck_requisition_items_est_unit_price')),
    sa.CheckConstraint('quantity > 0', name=op.f('ck_requisition_items_quantity')),
    sa.ForeignKeyConstraint(['company_id', 'product_id'], ['products.company_id', 'products.id'], name=op.f('fk_requisition_items_company_id_product_id')),
    sa.ForeignKeyConstraint(['company_id', 'requisition_id'], ['requisitions.company_id', 'requisitions.id'], name=op.f('fk_requisition_items_company_id_requisition_id')),
    sa.ForeignKeyConstraint(['company_id', 'unit_id'], ['units.company_id', 'units.id'], name=op.f('fk_requisition_items_company_id_unit_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_requisition_items')),
    sa.UniqueConstraint('company_id', 'id', name=op.f('uq_requisition_items_company_id_id'))
    )
    op.create_index(op.f('ix_requisition_items_product_id'), 'requisition_items', ['product_id'], unique=False)
    op.create_index(op.f('ix_requisition_items_requisition_id'), 'requisition_items', ['requisition_id'], unique=False)
    op.create_table('requisition_allocations',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('requisition_item_id', sa.Uuid(), nullable=False),
    sa.Column('po_item_id', sa.Uuid(), nullable=False),
    sa.Column('quantity', sa.Numeric(precision=18, scale=3), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("status IN ('ACTIVE', 'RELEASED')", name=op.f('ck_requisition_allocations_status')),
    sa.CheckConstraint('quantity >= 0', name=op.f('ck_requisition_allocations_quantity')),
    sa.ForeignKeyConstraint(['company_id', 'po_item_id'], ['purchase_order_items.company_id', 'purchase_order_items.id'], name=op.f('fk_requisition_allocations_company_id_po_item_id')),
    sa.ForeignKeyConstraint(['company_id', 'requisition_item_id'], ['requisition_items.company_id', 'requisition_items.id'], name=op.f('fk_requisition_allocations_company_id_requisition_item_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_requisition_allocations')),
    sa.UniqueConstraint('po_item_id', name=op.f('uq_requisition_allocations_po_item_id'))
    )
    op.create_index(op.f('ix_requisition_allocations_requisition_item_id_status'), 'requisition_allocations', ['requisition_item_id', 'status'], unique=False)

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
    op.drop_index(op.f('ix_requisition_allocations_requisition_item_id_status'), table_name='requisition_allocations')
    op.drop_table('requisition_allocations')
    op.drop_index(op.f('ix_requisition_items_requisition_id'), table_name='requisition_items')
    op.drop_index(op.f('ix_requisition_items_product_id'), table_name='requisition_items')
    op.drop_table('requisition_items')
    op.drop_index(op.f('ix_purchase_order_items_purchase_order_id'), table_name='purchase_order_items')
    op.drop_index(op.f('ix_purchase_order_items_product_id'), table_name='purchase_order_items')
    op.drop_table('purchase_order_items')
    op.drop_index(op.f('ix_requisitions_cost_centre_id'), table_name='requisitions')
    op.drop_table('requisitions')
    op.drop_index(op.f('ix_purchase_orders_supplier_id'), table_name='purchase_orders')
    op.drop_table('purchase_orders')
    op.drop_table('idempotency_keys')
