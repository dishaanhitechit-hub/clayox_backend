from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal

from app.core.document_engine.statuses import DRAFT, RETURNED
from app.models.document import Document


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
    # Statuses beyond the shared ones, e.g. {"APPROVED": {"ISSUED"}}.
    extra_transitions: dict[str, set[str]] = field(default_factory=dict)
    editable_statuses: frozenset[str] = frozenset({DRAFT, RETURNED})
    # Extra buttons for this type: (tenant, document) -> ["convert"].
    extra_actions: Callable[[object, Document], list[str]] = lambda tenant, document: []


_types: dict[str, DocumentType] = {}


def register(document_type: DocumentType) -> None:
    _types[document_type.code] = document_type


def get(code: str) -> DocumentType:
    return _types[code]


def all_types() -> list[DocumentType]:
    return list(_types.values())
