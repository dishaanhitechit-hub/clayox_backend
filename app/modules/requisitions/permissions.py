from app.core.authorization.registry import ModulePermissions, register

register(ModulePermissions(
    module="requisitions", label="Requisitions", administrative=False, by_project=True,
    actions={
        "view": "See requisitions",
        "create": "Write requisitions",
        "edit": "Edit drafts and returned requisitions, and their files",
        "submit": "Send for approval",
        "approve": "Approve, when given the task",
        "reject": "Reject, when given the task",
        "return": "Return for correction, when given the task",
        "cancel": "Cancel requisitions that were not ordered",
    },
))
