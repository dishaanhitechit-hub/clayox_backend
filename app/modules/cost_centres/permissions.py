from app.core.authorization.registry import ModulePermissions, register

register(ModulePermissions(
    module="cost_centres", label="CC codes", administrative=True, by_project=True,
    actions={
        "view": "See budgets, and CC codes that are not in use",
        "create": "Add CC codes",
        "edit": "Edit, activate and deactivate CC codes",
    },
))
