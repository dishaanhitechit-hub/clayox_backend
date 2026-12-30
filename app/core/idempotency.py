"""A double tap, or a retry after a lost reply, must not create two documents.

The app sends its own random Idempotency-Key with the request, and the same one
when it tries again. The key is saved in the same transaction as the document.
"""
import hashlib
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from flask import request
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from app.common.errors import ValidationError
from app.core.tenant_management.context import Tenant
from app.extensions import db
from app.models.idempotency_key import IdempotencyKey

KEEP = timedelta(days=7)


def once(tenant: Tenant, operation: str, create: Callable[[], object]):
    """Returns the ID that create() returned, now or the first time. No commit."""
    key = request.headers.get("Idempotency-Key")
    if key is None:
        return create()
    if not re.fullmatch(r"[\x21-\x7e]{8,100}", key):
        raise ValidationError("The Idempotency-Key needs 8 to 100 characters without spaces.",
                              code="IDEMPOTENCY_KEY_INVALID")
    body = json.dumps(request.get_json(silent=True), sort_keys=True)
    owner = {"company_id": tenant.company.id, "user_id": tenant.user.id}
    values = owner | {"operation": operation, "key": key}
    digest = hashlib.sha256(body.encode()).hexdigest()
    db.session.execute(delete(IdempotencyKey).where(
        IdempotencyKey.company_id == tenant.company.id, IdempotencyKey.user_id == tenant.user.id,
        IdempotencyKey.created_at < datetime.now(UTC) - KEEP))
    # A second request with this key waits here until the first one has finished.
    new_id = db.session.scalar(insert(IdempotencyKey).values(**values, request_hash=digest)
                               .on_conflict_do_nothing().returning(IdempotencyKey.id))
    if new_id is None:
        earlier = db.session.scalar(select(IdempotencyKey).filter_by(**values))
        if earlier.request_hash != digest:
            raise ValidationError("This Idempotency-Key was already used for another request.",
                                  code="IDEMPOTENCY_KEY_REUSED")
        return earlier.result_id
    result_id = create()
    db.session.get(IdempotencyKey, new_id).result_id = result_id
    db.session.flush()
    return result_id
