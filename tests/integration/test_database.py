import uuid

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.core import audit_engine
from app.extensions import db
from app.models.audit_log import AuditLog


def test_models_match_migrations(ctx, owner_engine):
    with owner_engine.connect() as connection:
        context = MigrationContext.configure(connection)
        assert compare_metadata(context, db.metadata) == []


def test_audit_record_masks_secrets(ctx):
    entity = uuid.uuid4()
    with ctx.test_request_context(headers={"User-Agent": "tests"}):
        audit_engine.record("user.updated", "user", entity,
                            before={"password_hash": "abc"}, after={"name": "A"})
        db.session.commit()
    row = db.session.scalar(select(AuditLog).where(AuditLog.entity_id == str(entity)))
    assert row.before == {"password_hash": "***"}
    assert row.after == {"name": "A"}
    assert row.user_agent == "tests"
    assert row.occurred_at.utcoffset().total_seconds() == 0


@pytest.mark.parametrize("statement", [
    "UPDATE audit_logs SET action = 'x'", "DELETE FROM audit_logs", "TRUNCATE audit_logs",
])
def test_audit_log_is_append_only_even_for_the_owner(ctx, owner_engine, statement):
    with pytest.raises(DBAPIError, match="permission denied"):
        db.session.execute(text(statement))
    with owner_engine.connect() as connection:
        with pytest.raises(DBAPIError, match="append-only"):
            connection.execute(text(statement))


def test_app_role_cannot_change_tables(ctx):
    with pytest.raises(DBAPIError):
        db.session.execute(text("DROP TRIGGER audit_logs_append_only ON audit_logs"))
