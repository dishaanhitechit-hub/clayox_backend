from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix

from app.config import load_config


def create_app(config: dict | None = None) -> Flask:
    from app.core import register_core
    from app.core.tenant_management.scope import enforce_scope
    from app.extensions import create_api, db, limiter, migrate
    from app.middleware.request_context import register_request_context
    from app.models import load_models
    from app.modules import register_commands, register_modules
    from app.utils.logging import configure_logging

    app = Flask(__name__, static_folder=None)
    app.config.from_mapping(load_config())
    app.config.update(config or {})
    app.url_map.strict_slashes = False
    configure_logging(app.config["LOG_LEVEL"])

    if app.config["TRUSTED_PROXIES"]:
        hops = app.config["TRUSTED_PROXIES"]
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=hops, x_proto=hops, x_host=hops)

    # First, so even a rate-limited request gets a correlation ID.
    register_request_context(app)
    db.init_app(app)
    load_models()
    enforce_scope()
    migrate.init_app(app, db)
    limiter.init_app(app)

    api = create_api()
    api.init_app(app)
    register_core(api)
    register_modules(api)
    register_commands(app)
    return app
