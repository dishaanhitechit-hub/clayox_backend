"""Every module declares its own permissions here, in its permissions.py."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ModulePermissions:
    module: str
    label: str
    actions: dict[str, str]  # action -> what it allows, shown to admins
    # True: users, master data and similar. Company Admins may always do these.
    # False: business documents. Admins need a role, like everybody else.
    administrative: bool
    # True: a role in one project counts for that project's records.
    by_project: bool


_modules: dict[str, ModulePermissions] = {}


def register(permissions: ModulePermissions) -> None:
    _modules[permissions.module] = permissions


def get(module: str) -> ModulePermissions:
    return _modules[module]


def catalogue() -> list[ModulePermissions]:
    return sorted(_modules.values(), key=lambda item: item.label)
