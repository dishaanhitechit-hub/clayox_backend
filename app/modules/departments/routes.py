from flask import g
from flask_smorest import Blueprint

from app.common.schemas import PageQuery, data_of, page_of
from app.core.authorization import require_permission
from app.core.tenant_management.context import require_company
from app.modules.departments import service
from app.modules.departments.schemas import (
    DepartmentCreate, DepartmentOutput, DepartmentUpdate,
)

blp = Blueprint("departments", __name__, url_prefix="/api/departments",
                description="Departments of the selected company")


@blp.get("")
@require_company
@blp.arguments(PageQuery, location="query")
@blp.response(200, page_of(DepartmentOutput))
def list_departments(query):
    return service.list_departments(g.tenant, query)


@blp.post("")
@require_permission("departments", "create")
@blp.arguments(DepartmentCreate)
@blp.response(201, data_of(DepartmentOutput))
def create_department(data):
    return {"data": service.create_department(g.tenant, data)}


@blp.get("/<uuid:department_id>")
@require_company
@blp.response(200, data_of(DepartmentOutput))
def get_department(department_id):
    return {"data": service.get_department(g.tenant, department_id)}


@blp.put("/<uuid:department_id>")
@require_permission("departments", "edit")
@blp.arguments(DepartmentUpdate)
@blp.response(200, data_of(DepartmentOutput))
def update_department(data, department_id):
    return {"data": service.update_department(g.tenant, department_id, data)}
