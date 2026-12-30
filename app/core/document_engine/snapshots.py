"""Turns document content into JSON, and finds what changed between two saves."""
import hashlib
import hmac
import re
from datetime import date
from decimal import Decimal
from uuid import UUID

from flask import current_app

from app.utils.masking import MASK, mask


def _marker(value) -> str:
    """Hides a secret but still shows that it changed."""
    key = current_app.config["SECRET_KEY"].encode()
    return MASK + hmac.new(key, repr(value).encode(), hashlib.sha256).hexdigest()[:8]


def _plain(value):
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, Decimal):
        # 5 and 5.0000 are the same amount.
        return format(value.normalize() if value else Decimal(0), "f")
    if isinstance(value, (UUID, date)):  # datetime is a date too
        return value.isoformat() if isinstance(value, date) else str(value)
    if value is None or isinstance(value, (str, int, bool)):
        return value
    raise TypeError(f"{type(value).__name__} cannot be stored in a revision")


def build(content: dict, masked_fields: frozenset[str]) -> dict:
    return mask(_plain(content), masked_fields, _marker)


def diff(before, after, path: str = "") -> list[dict]:
    """A list of {"path", "before", "after"}, such as items[2].quantity."""
    if before == after:
        return []
    if isinstance(before, dict) and isinstance(after, dict):
        changes = []
        for key in [*before, *(key for key in after if key not in before)]:
            inner = f"{path}.{key}" if path else key
            changes += diff(before.get(key), after.get(key), inner)
        return changes
    if isinstance(before, list) and isinstance(after, list) and _have_ids(before + after):
        old = {row["id"]: (number, row) for number, row in enumerate(before, 1)}
        new = {row["id"]: (number, row) for number, row in enumerate(after, 1)}
        changes = []
        for key, (number, row) in new.items():
            changes += diff(old[key][1] if key in old else None, row, f"{path}[{number}]")
        for key, (number, row) in old.items():
            if key not in new:
                changes += diff(row, None, f"{path}[{number}]")
        if not changes:
            changes = [{"path": path, "before": list(old), "after": list(new)}]  # new order
        return changes
    return [{"path": path, "before": before, "after": after}]


def touches(path: str, fields: frozenset[str]) -> bool:
    """Is this change about one of the fields? Row numbers do not matter, and a
    whole row added or removed touches every field in it."""
    if not fields:
        return True
    path = re.sub(r"\[\d+\]", "", path)
    return any(path == field or path.startswith(f"{field}.") or field.startswith(f"{path}.")
               for field in fields)


def _have_ids(rows: list) -> bool:
    return all(isinstance(row, dict) and "id" in row for row in rows)
