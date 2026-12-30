"""Business modules. Each one owns its routes, rules and queries."""


def register_permissions() -> None:
    """Each import adds that module's permissions to the catalogue."""
    import app.modules.cost_centres.permissions
    import app.modules.departments.permissions
    import app.modules.products.permissions
    import app.modules.projects.permissions
    import app.modules.purchase_orders.permissions
    import app.modules.requisitions.permissions
    import app.modules.suppliers.permissions
    import app.modules.users.permissions  # noqa: F401


def register_modules(api) -> None:
    import app.modules.auth.events
    import app.modules.purchase_orders.events
    import app.modules.requisitions.events  # noqa: F401
    from app.modules.auth.routes import blp as auth
    from app.modules.companies.routes import blp as companies
    from app.modules.cost_centres.routes import blp as cost_centres
    from app.modules.departments.routes import blp as departments
    from app.modules.procurement.routes import blp as procurement
    from app.modules.products.routes import blp as products
    from app.modules.projects.routes import blp as projects
    from app.modules.purchase_orders.routes import blp as purchase_orders
    from app.modules.requisitions.routes import blp as requisitions
    from app.modules.roles_permissions.routes import permissions, roles
    from app.modules.suppliers.routes import blp as suppliers
    from app.modules.users.routes import blp as users

    register_permissions()

    for blueprint in (auth, users, companies, projects, departments,
                      roles, permissions, cost_centres, products, suppliers,
                      requisitions, purchase_orders, procurement):
        api.register_blueprint(blueprint)


def register_commands(app) -> None:
    from app.modules.users.commands import create_super_admin

    app.cli.add_command(create_super_admin)
