"""Shared statuses, and which may follow which."""

DRAFT = "DRAFT"
SUBMITTED = "SUBMITTED"
PENDING_APPROVAL = "PENDING_APPROVAL"
PARTIALLY_APPROVED = "PARTIALLY_APPROVED"
APPROVED = "APPROVED"
RETURNED = "RETURNED"
REJECTED = "REJECTED"
CANCELLED = "CANCELLED"

TRANSITIONS: dict[str, set[str]] = {
    DRAFT: {SUBMITTED, CANCELLED},
    # Stays here only while no approver can be found.
    SUBMITTED: {PENDING_APPROVAL, CANCELLED},
    PENDING_APPROVAL: {PARTIALLY_APPROVED, APPROVED, RETURNED, REJECTED, CANCELLED},
    PARTIALLY_APPROVED: {APPROVED, RETURNED, REJECTED, CANCELLED},
    RETURNED: {SUBMITTED, CANCELLED},
    APPROVED: {CANCELLED},
}
REMARKS_REQUIRED = {RETURNED, REJECTED}

EVENT_FOR_STATUS = {
    SUBMITTED: "DOCUMENT_SUBMITTED",
    PENDING_APPROVAL: "APPROVAL_STARTED",
    PARTIALLY_APPROVED: "DOCUMENT_APPROVED",
    APPROVED: "DOCUMENT_APPROVED",
    RETURNED: "DOCUMENT_RETURNED",
    REJECTED: "DOCUMENT_REJECTED",
    CANCELLED: "DOCUMENT_CANCELLED",
}

EVENT_LABELS = {
    "DOCUMENT_CREATED": "Created",
    "DRAFT_SAVED": "Draft saved",
    "DOCUMENT_UPDATED": "Updated",
    "DOCUMENT_REVISION_CREATED": "New revision",
    "DOCUMENT_SUBMITTED": "Submitted for approval",
    "DOCUMENT_RESUBMITTED": "Submitted again",
    "APPROVAL_STARTED": "Approval started",
    "APPROVAL_ASSIGNED": "Approval assigned",
    "APPROVAL_BLOCKED": "Waiting: no approver found",
    "APPROVALS_CARRIED_FORWARD": "Earlier approvals kept",
    "APPROVAL_DELEGATED": "Approval passed to a colleague",
    "APPROVAL_REASSIGNED": "Approver changed",
    "CLARIFICATION_REQUESTED": "Question asked",
    "CLARIFICATION_ANSWERED": "Question answered",
    "DOCUMENT_APPROVED": "Approved",
    "DOCUMENT_REJECTED": "Rejected",
    "DOCUMENT_RETURNED": "Returned for correction",
    "DOCUMENT_CANCELLED": "Cancelled",
    "DOCUMENT_FINALIZED": "Finalized",
    "DOCUMENT_CONVERTED": "Ordered",
    "CONVERSION_CHANGED": "Ordered quantity changed",
    "DOCUMENT_ISSUED": "Issued to the supplier",
    "DOCUMENT_REVISING": "Opened for a change",
    "ATTACHMENT_ADDED": "File added",
    "ATTACHMENT_REMOVED": "File removed",
}


def allowed_next(document_type, status: str) -> set[str]:
    return TRANSITIONS.get(status, set()) | document_type.extra_transitions.get(status, set())
