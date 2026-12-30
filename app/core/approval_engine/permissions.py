from app.core.authorization.registry import ModulePermissions, register

# Approving is not here: that needs a task, and the document module's own rights.
register(ModulePermissions(
    module="approvals", label="Approval setup", administrative=True, by_project=False,
    actions={
        "view": "See workflows and running approvals",
        "configure": "Change workflows, replace approvers and restart blocked approvals",
    },
))
