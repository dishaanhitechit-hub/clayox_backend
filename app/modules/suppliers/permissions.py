from app.core.authorization.registry import ModulePermissions, register

register(ModulePermissions(
    module="suppliers", label="Suppliers", administrative=True, by_project=False,
    actions={
        "view": "See suppliers, without full bank details",
        "create": "Add suppliers",
        "edit": "Edit, activate and deactivate suppliers",
        "configure": "See and change suppliers' bank details",
    },
))
