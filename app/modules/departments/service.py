from app.common.errors import Conflict, NotFound, ValidationError
from app.common.records import check_version, paginate
from app.core import audit_engine
from app.core.tenant_management.context import Tenant, find_member
from app.extensions import db
from app.models.department import Department
from app.modules.departments import repository

AUDITED = ("name", "head_membership_id", "is_active")


def list_departments(tenant: Tenant, query: dict) -> dict:
    return paginate(repository.search(tenant.company.id, query), query)


def get_department(tenant: Tenant, department_id) -> Department:
    department = repository.by_id(tenant.company.id, department_id)
    if department is None:
        raise NotFound
    return department


def require_active(company_id, department_id) -> Department:
    """For other modules: the department a record is about to be linked to."""
    department = repository.by_id(company_id, department_id)
    if department is None or not department.is_active:
        raise ValidationError(fields={"department_id": ["Not found."]})
    return department


def create_department(tenant: Tenant, data: dict) -> Department:
    department = Department(company_id=tenant.company.id)
    _fill(tenant, department, data)
    db.session.add(department)
    db.session.flush()
    audit_engine.record("department.created", "department", department.id,
                        company_id=tenant.company.id,
                        after=audit_engine.snapshot(department, AUDITED))
    db.session.commit()
    return department


def update_department(tenant: Tenant, department_id, data: dict) -> Department:
    department = get_department(tenant, department_id)
    check_version(department, data["row_version"])
    before = audit_engine.snapshot(department, AUDITED)
    _fill(tenant, department, data)
    department.is_active = data["is_active"]
    db.session.flush()
    audit_engine.record("department.updated", "department", department.id,
                        company_id=tenant.company.id, before=before,
                        after=audit_engine.snapshot(department, AUDITED))
    db.session.commit()
    return department


def _fill(tenant: Tenant, department: Department, data: dict) -> None:
    same_name = repository.by_name(tenant.company.id, data["name"])
    if same_name and same_name.id != department.id:
        raise Conflict("This department name is already used.", code="NAME_IN_USE")
    department.name = data["name"]

    head = None
    if data["head_user_id"]:
        head = find_member(tenant.company.id, data["head_user_id"], active_only=False)
        unchanged = head is not None and head.id == department.head_membership_id
        usable = head is not None and head.is_active and head.user.is_active
        if not (unchanged or usable):
            raise ValidationError(fields={"head_user_id": ["Not an active user of this company."]})
    department.head = head
