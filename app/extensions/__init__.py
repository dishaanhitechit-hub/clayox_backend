"""Flask extensions, created here and connected to the app in create_app()."""
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy

from app.common.api import ClayoxApi
from app.models.base import Base

db = SQLAlchemy(model_class=Base)
migrate = Migrate()
limiter = Limiter(key_func=get_remote_address)


def create_api() -> ClayoxApi:
    # flask-smorest keeps state per app, so each app gets its own.
    return ClayoxApi()
