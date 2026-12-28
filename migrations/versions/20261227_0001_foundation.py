"""Foundation: app role rights, append-only guard, outbox and audit tables"""
from alembic import op
import sqlalchemy as sa
from flask import current_app
from sqlalchemy.dialects import postgresql

revision = "0001_foundation"
down_revision = None
branch_labels = None
depends_on = None


def _app_role():
    """Quoted name of the limited role, or None when one role does everything."""
    role = current_app.config["APP_DB_ROLE"]
    return op.get_bind().dialect.identifier_preparer.quote(role) if role else None


def upgrade():
    role = _app_role()
    if role:
        # Applies to every table later migrations create as this owner.
        op.execute(
            "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {role}"
        )
        op.execute(
            "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
            f"GRANT USAGE, SELECT ON SEQUENCES TO {role}"
        )

    op.execute("""
        CREATE FUNCTION refuse_history_change() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '% is append-only', TG_TABLE_NAME
                USING ERRCODE = 'insufficient_privilege';
        END $$
    """)

    op.create_table(
        "outbox_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(100), nullable=False),
        sa.Column("company_id", sa.Uuid()),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("correlation_id", sa.Uuid()),
        sa.Column("status", sa.String(20), server_default="PENDING", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('PENDING', 'DONE', 'FAILED')",
                           name=op.f("ck_outbox_events_status")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_outbox_events")),
    )
    op.create_index("ix_outbox_events_pending", "outbox_events", ["available_at"],
                    postgresql_where=sa.text("status = 'PENDING'"))

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("company_id", sa.Uuid()),
        sa.Column("actor_id", sa.Uuid()),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("entity_type", sa.String(100), nullable=False),
        sa.Column("entity_id", sa.String(100)),
        sa.Column("before", postgresql.JSONB()),
        sa.Column("after", postgresql.JSONB()),
        sa.Column("ip_address", sa.String(45)),
        sa.Column("user_agent", sa.String(300)),
        sa.Column("correlation_id", sa.Uuid()),
        sa.Column("occurred_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
    )
    op.create_index("ix_audit_logs_company_id_occurred_at", "audit_logs",
                    ["company_id", "occurred_at"])
    op.create_index("ix_audit_logs_entity_type_entity_id", "audit_logs",
                    ["entity_type", "entity_id"])
    op.execute("""
        CREATE TRIGGER audit_logs_append_only
        BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_logs
        FOR EACH STATEMENT EXECUTE FUNCTION refuse_history_change()
    """)
    if role:
        op.execute(f"REVOKE UPDATE, DELETE ON audit_logs FROM {role}")


def downgrade():
    op.drop_table("audit_logs")
    op.drop_table("outbox_events")
    op.execute("DROP FUNCTION refuse_history_change()")
    role = _app_role()
    if role:
        op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public "
                   f"REVOKE ALL ON SEQUENCES FROM {role}")
        op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public "
                   f"REVOKE ALL ON TABLES FROM {role}")
