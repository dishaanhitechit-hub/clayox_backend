from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal

from app.core.document_engine.statuses import DRAFT, RETURNED
from app.models.document import Document


def _nothing(tenant, document: Document) -> None:
    pass


@dataclass(frozen=True)
class Hooks:
    """The module's own work when an approval ends. Runs in the same transaction,
    so if it fails, the decision is not saved either."""

    on_approved: Callable[[object, Document], None] = _nothing
    on_rejected: Callable[[object, Document], None] = _nothing
    on_returned: Callable[[object, Document], None] = _nothing


@dataclass(frozen=True)
class DocumentType:
    code: str           # stored in the database, e.g. "REQUISITION"
    module: str         # permission module, e.g. "requisitions"
    label: str          # shown to people, e.g. "Material Requisition"
    number_prefix: str  # e.g. "REQ"
    # The module's own data as plain dicts and lists, kept in every revision.
    # Give list rows an "id", so that changes are matched to the right row.
    snapshot: Callable[[Document], dict]
    amount: Callable[[Document], Decimal] = lambda document: Decimal(0)
    title: Callable[[Document], str | None] = lambda document: None
    masked_fields: frozenset[str] = frozenset()
    # Paths in the snapshot, e.g. {"items.quantity", "cost_centre_id"}. A change to
    # one of them after a return always needs every approval again. With none
    # declared, every change counts.
    significant_fields: frozenset[str] = frozenset()
    # Statuses beyond the shared ones, e.g. {"APPROVED": {"ISSUED"}}.
    extra_transitions: dict[str, set[str]] = field(default_factory=dict)
    editable_statuses: frozenset[str] = frozenset({DRAFT, RETURNED})
    hooks: Hooks = Hooks()
    # Extra buttons for this type: (tenant, document) -> ["convert"].
    extra_actions: Callable[[object, Document], list[str]] = lambda tenant, document: []


_types: dict[str, DocumentType] = {}
# Called inside the transaction after every status change: (tenant, document).
_status_listeners: list[Callable] = []


def register(document_type: DocumentType) -> None:
    _types[document_type.code] = document_type


def on_status_change(listener: Callable) -> Callable:
    """For other engines, which this one must not import."""
    if listener not in _status_listeners:
        _status_listeners.append(listener)
    return listener


def status_listeners() -> tuple[Callable, ...]:
    return tuple(_status_listeners)


def find(code: str) -> DocumentType | None:
    return _types.get(code)


def get(code: str) -> DocumentType:
    return _types[code]


def all_types() -> list[DocumentType]:
    return list(_types.values())
