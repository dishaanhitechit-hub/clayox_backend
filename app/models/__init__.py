"""All SQLAlchemy models live in this package and nowhere else.

Import models from their own file, e.g. ``from app.models.audit_log import AuditLog``.
``load_models`` imports every file so migrations see all tables.
"""
import importlib
import pkgutil


def load_models() -> None:
    for module in pkgutil.iter_modules(__path__):
        importlib.import_module(f"{__name__}.{module.name}")
