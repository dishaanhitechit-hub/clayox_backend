"""Business modules. Each one owns its routes, rules and queries."""


def register_permissions() -> None:
    """Each import adds that module's permissions to the catalogue."""
    import app.modules.departments.permissions
    import app.modules.projects.permissions
    import app.modules.users.permissions  # noqa: F401


def register_modules(api) -> None:
    from app.modules.auth import events  # noqa: F401  (subscribes its handlers)
    from app.modules.auth.routes import blp as auth
    from app.modules.companies.routes import blp as companies
    from app.modules.departments.routes import blp as departments
    from app.modules.projects.routes import blp as projects
    from app.modules.roles_permissions.routes import permissions, roles
    from app.modules.users.routes import blp as users

    register_permissions()

    for blueprint in (auth, users, companies, projects, departments,
                      roles, permissions):
        api.register_blueprint(blueprint)


def register_commands(app) -> None:
    from app.modules.users.commands import create_super_admin

    app.cli.add_command(create_super_admin)
