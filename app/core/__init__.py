"""Shared engines. Nothing here may import from app.modules."""


def register_core(api) -> None:
    import app.core.approval_engine.permissions  # noqa: F401
    from app.core.approval_engine.routes import blp as approvals
    from app.core.document_engine.routes import blp as documents
    from app.core.health.routes import blp as health

    api.register_blueprint(health)
    api.register_blueprint(documents)
    api.register_blueprint(approvals)
