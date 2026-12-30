from app.core.authorization.registry import ModulePermissions, register

register(ModulePermissions(
    module="purchase_orders", label="Purchase orders", administrative=False, by_project=True,
    actions={
        "view": "See purchase orders",
        "create": "Order from approved requisitions",
        "edit": "Edit drafts and returned orders, and start changing an issued order",
        "submit": "Send for approval",
        "approve": "Approve, when given the task",
        "reject": "Reject, when given the task",
        "return": "Return for correction, when given the task",
        "cancel": "Cancel orders",
        "issue": "Issue approved orders to the supplier",
    },
))
