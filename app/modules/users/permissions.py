from app.core.authorization.registry import ModulePermissions, register

register(ModulePermissions(
    module="users", label="Users", administrative=True, by_project=False,
    actions={
        "view": "See users",
        "create": "Add users",
        "edit": "Edit, activate and deactivate users",
    },
))
