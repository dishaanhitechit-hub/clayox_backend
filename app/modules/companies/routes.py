from flask_smorest import Blueprint

from app.common.schemas import DONE, Done, data_of, page_of
from app.core.authentication import require_auth, require_super_admin
from app.modules.companies import service
from app.modules.companies.schemas import (
    AdminCreate, CompanyCreate, CompanyOutput, CompanyQuery, CompanySettings, CompanyUpdate,
)
from app.modules.users.schemas import UserCreated, UserOutput

blp = Blueprint("companies", __name__, url_prefix="/api/companies",
                description="Companies, their settings and their admins")


@blp.get("")
@require_auth
@blp.arguments(CompanyQuery, location="query")
@blp.response(200, page_of(CompanyOutput))
def list_companies(query):
    """Super Admin: all companies. Others: the companies they belong to."""
    return service.list_companies(query)


@blp.post("")
@require_super_admin
@blp.arguments(CompanyCreate)
@blp.response(201, data_of(CompanyOutput))
def create_company(data):
    return {"data": service.create_company(data)}


@blp.get("/<uuid:company_id>")
@require_auth
@blp.response(200, data_of(CompanyOutput))
def get_company(company_id):
    return {"data": service.get_company(company_id)}


@blp.put("/<uuid:company_id>")
@require_super_admin
@blp.arguments(CompanyUpdate)
@blp.response(200, data_of(CompanyOutput))
def update_company(data, company_id):
    return {"data": service.update_company(company_id, data)}


@blp.post("/<uuid:company_id>/activate")
@require_super_admin
@blp.response(200, data_of(CompanyOutput))
def activate(company_id):
    return {"data": service.set_active(company_id, True)}


@blp.post("/<uuid:company_id>/deactivate")
@require_super_admin
@blp.response(200, data_of(CompanyOutput))
def deactivate(company_id):
    """Its users lose access at once. No data is deleted."""
    return {"data": service.set_active(company_id, False)}


@blp.get("/<uuid:company_id>/settings")
@require_auth
@blp.response(200, data_of(CompanySettings))
def get_settings(company_id):
    return {"data": service.get_settings(company_id)}


@blp.put("/<uuid:company_id>/settings")
@require_auth
@blp.arguments(CompanySettings)
@blp.response(200, data_of(CompanySettings))
def update_settings(data, company_id):
    """Company Admin or Super Admin."""
    return {"data": service.update_settings(company_id, data)}


@blp.get("/<uuid:company_id>/admins")
@require_super_admin
@blp.response(200, data_of(UserOutput, many=True))
def list_admins(company_id):
    return {"data": service.list_admins(company_id)}


@blp.post("/<uuid:company_id>/admins")
@require_super_admin
@blp.arguments(AdminCreate)
@blp.response(201, data_of(UserCreated))
def add_admin(data, company_id):
    return {"data": service.add_admin(company_id, data)}


@blp.delete("/<uuid:company_id>/admins/<uuid:user_id>")
@require_super_admin
@blp.response(200, data_of(Done))
def remove_admin(company_id, user_id):
    service.remove_admin(company_id, user_id)
    return DONE
