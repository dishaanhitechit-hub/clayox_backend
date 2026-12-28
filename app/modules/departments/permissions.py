from app.core.authorization.registry import ModulePermissions, register

register(ModulePermissions(
    module="departments", label="Departments", administrative=True, by_project=False,
    actions={
        "create": "Add departments",
        "edit": "Edit departments",
    },
))
