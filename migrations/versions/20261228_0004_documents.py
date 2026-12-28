"""Document Engine: documents, revisions, events, attachments, numbers"""
from alembic import op
from flask import current_app
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0004_documents'
down_revision = '0003_authorization'
branch_labels = None
depends_on = None

TABLES = ("documents", "document_revisions", "document_events", "attachments",
          "number_sequences")
APPEND_ONLY = ("document_revisions", "document_events")


def upgrade():
    op.create_table('number_sequences',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.Column('prefix', sa.String(length=20), nullable=False),
    sa.Column('financial_year', sa.String(length=10), nullable=False),
    sa.Column('last_value', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id', 'project_id'], ['projects.company_id', 'projects.id'], name=op.f('fk_number_sequences_company_id_project_id')),
    sa.PrimaryKeyConstraint('company_id', 'project_id', 'prefix', 'financial_year', name=op.f('pk_number_sequences'))
    )
    op.create_table('documents',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.Column('department_id', sa.Uuid(), nullable=True),
    sa.Column('doc_type', sa.String(length=40), nullable=False),
    sa.Column('doc_number', sa.String(length=100), nullable=False),
    sa.Column('module', sa.String(length=50), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=True),
    sa.Column('status', sa.String(length=30), nullable=False),
    sa.Column('current_revision', sa.Integer(), nullable=False),
    sa.Column('amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('created_by_id', sa.Uuid(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('row_version', sa.Integer(), nullable=False),
    sa.CheckConstraint('amount >= 0', name=op.f('ck_documents_amount')),
    sa.ForeignKeyConstraint(['company_id', 'department_id'], ['departments.company_id', 'departments.id'], name=op.f('fk_documents_company_id_department_id')),
    sa.ForeignKeyConstraint(['company_id', 'project_id'], ['projects.company_id', 'projects.id'], name=op.f('fk_documents_company_id_project_id')),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name=op.f('fk_documents_created_by_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_documents')),
    sa.UniqueConstraint('company_id', 'doc_type', 'doc_number', name=op.f('uq_documents_company_id_doc_type_doc_number')),
    sa.UniqueConstraint('company_id', 'id', name=op.f('uq_documents_company_id_id'))
    )
    op.create_index(op.f('ix_documents_company_id_doc_type_status'), 'documents', ['company_id', 'doc_type', 'status'], unique=False)
    op.create_index(op.f('ix_documents_created_by_id'), 'documents', ['created_by_id'], unique=False)
    op.create_index(op.f('ix_documents_department_id'), 'documents', ['department_id'], unique=False)
    op.create_index(op.f('ix_documents_project_id'), 'documents', ['project_id'], unique=False)
    op.create_table('attachments',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('document_id', sa.Uuid(), nullable=False),
    sa.Column('revision_no', sa.Integer(), nullable=False),
    sa.Column('file_name', sa.String(length=200), nullable=False),
    sa.Column('content_type', sa.String(length=100), nullable=False),
    sa.Column('size', sa.BigInteger(), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('storage_key', sa.String(length=200), nullable=False),
    sa.Column('uploaded_by_id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('removed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('removed_by_id', sa.Uuid(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['company_id', 'document_id'], ['documents.company_id', 'documents.id'], name=op.f('fk_attachments_company_id_document_id')),
    sa.ForeignKeyConstraint(['removed_by_id'], ['users.id'], name=op.f('fk_attachments_removed_by_id')),
    sa.ForeignKeyConstraint(['uploaded_by_id'], ['users.id'], name=op.f('fk_attachments_uploaded_by_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_attachments')),
    sa.UniqueConstraint('storage_key', name=op.f('uq_attachments_storage_key'))
    )
    op.create_index(op.f('ix_attachments_document_id'), 'attachments', ['document_id'], unique=False)
    op.create_table('document_events',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=True), nullable=False),
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.Column('document_id', sa.Uuid(), nullable=False),
    sa.Column('doc_type', sa.String(length=40), nullable=False),
    sa.Column('revision_no', sa.Integer(), nullable=False),
    sa.Column('event_type', sa.String(length=50), nullable=False),
    sa.Column('actor_id', sa.Uuid(), nullable=True),
    sa.Column('previous_status', sa.String(length=30), nullable=True),
    sa.Column('new_status', sa.String(length=30), nullable=True),
    sa.Column('remarks', sa.Text(), nullable=True),
    sa.Column('metadata', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('correlation_id', sa.Uuid(), nullable=True),
    sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
    sa.ForeignKeyConstraint(['actor_id'], ['users.id'], name=op.f('fk_document_events_actor_id')),
    sa.ForeignKeyConstraint(['company_id', 'document_id'], ['documents.company_id', 'documents.id'], name=op.f('fk_document_events_company_id_document_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_document_events'))
    )
    op.create_index(op.f('ix_document_events_document_id_id'), 'document_events', ['document_id', 'id'], unique=False)
    op.create_table('document_revisions',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('document_id', sa.Uuid(), nullable=False),
    sa.Column('revision_no', sa.Integer(), nullable=False),
    sa.Column('snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('changes', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_by_id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['company_id', 'document_id'], ['documents.company_id', 'documents.id'], name=op.f('fk_document_revisions_company_id_document_id')),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name=op.f('fk_document_revisions_created_by_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_document_revisions')),
    sa.UniqueConstraint('document_id', 'revision_no', name=op.f('uq_document_revisions_document_id_revision_no'))
    )
    op.add_column('companies', sa.Column('document_number_format', sa.String(length=60), server_default='{TYPE}/{PROJECT}/{FY}/{SEQ}', nullable=False))

    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY company_isolation ON {table} "
                   "USING (company_in_scope(company_id))")
    role = current_app.config["APP_DB_ROLE"]
    for table in APPEND_ONLY:
        op.execute(f"CREATE TRIGGER {table}_append_only "
                   f"BEFORE UPDATE OR DELETE OR TRUNCATE ON {table} "
                   "FOR EACH STATEMENT EXECUTE FUNCTION refuse_history_change()")
        if role:
            quoted = op.get_bind().dialect.identifier_preparer.quote(role)
            op.execute(f"REVOKE UPDATE, DELETE ON {table} FROM {quoted}")


def downgrade():
    op.drop_column('companies', 'document_number_format')
    op.drop_table('document_revisions')
    op.drop_index(op.f('ix_document_events_document_id_id'), table_name='document_events')
    op.drop_table('document_events')
    op.drop_index(op.f('ix_attachments_document_id'), table_name='attachments')
    op.drop_table('attachments')
    op.drop_index(op.f('ix_documents_project_id'), table_name='documents')
    op.drop_index(op.f('ix_documents_department_id'), table_name='documents')
    op.drop_index(op.f('ix_documents_created_by_id'), table_name='documents')
    op.drop_index(op.f('ix_documents_company_id_doc_type_status'), table_name='documents')
    op.drop_table('documents')
    op.drop_table('number_sequences')
