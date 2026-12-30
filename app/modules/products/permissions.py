from app.core.authorization.registry import ModulePermissions, register

# Every member can see products: anyone may need to request one.
register(ModulePermissions(
    module="products", label="Products", administrative=True, by_project=False,
    actions={
        "create": "Add products",
        "edit": "Edit, activate and deactivate products",
        "configure": "Add and edit product categories and units",
    },
))
