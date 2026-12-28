from app.core.authorization.registry import ModulePermissions, register

register(ModulePermissions(
    module="projects", label="Projects", administrative=True, by_project=True,
    actions={
        "view": "See projects without being a member",
        "edit": "Edit project details",
        "configure": "Add and remove project members",
    },
))
