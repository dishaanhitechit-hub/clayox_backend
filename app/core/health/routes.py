import logging

from flask_smorest import Blueprint
from marshmallow import Schema, fields
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.common.errors import AppError
from app.common.schemas import data_of
from app.extensions import db, limiter

log = logging.getLogger(__name__)
blp = Blueprint("health", __name__, url_prefix="/api/health", description="Service health")
limiter.exempt(blp)


class HealthSchema(Schema):
    status = fields.String(required=True)


class ServiceUnavailable(AppError):
    status = 503
    code = "SERVICE_UNAVAILABLE"
    message = "The database is not available."


@blp.get("")
@blp.response(200, data_of(HealthSchema))
def live():
    """Is the process running?"""
    return {"data": {"status": "ok"}}


@blp.get("/ready")
@blp.response(200, data_of(HealthSchema))
@blp.alt_response(503, description="Database not available")
def ready():
    """Can the process reach the database?"""
    try:
        db.session.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        log.error("database not available", extra={"error_type": type(error).__name__})
        raise ServiceUnavailable from None
    return {"data": {"status": "ok"}}
