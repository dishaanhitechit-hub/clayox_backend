"""Settings, read only from environment variables."""
import base64
import hashlib
import os

from cryptography.fernet import Fernet
from redis.backoff import NoBackoff
from redis.retry import Retry

DEV_SECRET = "development-only-secret"


class ConfigError(RuntimeError):
    pass


def database_url(value: str | None) -> str | None:
    """Accept the usual postgresql:// form and select the psycopg 3 driver."""
    for prefix in ("postgresql://", "postgres://"):
        if value and value.startswith(prefix):
            return "postgresql+psycopg://" + value[len(prefix):]
    return value


def _integer(env, name: str, default: int) -> int:
    try:
        return int(env.get(name) or default)
    except ValueError:
        raise ConfigError(f"{name} must be a whole number") from None


def _encryption_keys(env) -> list[str]:
    """The first key writes, all of them read. That allows changing the key."""
    keys = [key.strip() for key in env.get("ENCRYPTION_KEYS", "").split(",") if key.strip()]
    try:
        for key in keys:
            Fernet(key)
    except ValueError:
        raise ConfigError("ENCRYPTION_KEYS is not valid. See .env.example") from None
    if keys:
        return keys
    # Development only: production refuses to start without its own key.
    secret = (env.get("SECRET_KEY") or DEV_SECRET).encode()
    return [base64.urlsafe_b64encode(hashlib.sha256(b"fields:" + secret).digest()).decode()]


def load_config(env=None) -> dict:
    env = os.environ if env is None else env
    app_env = env.get("APP_ENV", "development")
    if app_env not in ("development", "testing", "production"):
        raise ConfigError(f"APP_ENV has an unknown value: {app_env}")

    prefix = "TEST_" if app_env == "testing" else ""
    url = database_url(env.get(f"{prefix}DATABASE_URL"))
    if not url:
        raise ConfigError(f"{prefix}DATABASE_URL is not set. See .env.example")

    config = {
        "APP_ENV": app_env,
        "TESTING": app_env == "testing",
        "SECRET_KEY": env.get("SECRET_KEY") or DEV_SECRET,
        "ENCRYPTION_KEYS": _encryption_keys(env),
        "MAX_CONTENT_LENGTH": _integer(env, "MAX_UPLOAD_MB", 20) * 1024 * 1024,
        "STORAGE_DIR": os.path.abspath(env.get("STORAGE_DIR") or "storage"),
        "TRUSTED_PROXIES": _integer(env, "TRUSTED_PROXIES", 0),
        "FRONTEND_URL": env.get("FRONTEND_URL", "http://localhost:3000").rstrip("/"),
        "COOKIE_SECURE": app_env == "production",
        "LOG_LEVEL": env.get("LOG_LEVEL", "INFO").upper(),
        # Database
        "SQLALCHEMY_DATABASE_URI": url,
        "MIGRATION_DATABASE_URI": database_url(
            env.get(f"{prefix}MIGRATION_DATABASE_URL")
        ) or url,
        "APP_DB_ROLE": env.get("APP_DB_ROLE") or None,
        "SQLALCHEMY_ENGINE_OPTIONS": {
            "pool_pre_ping": True,
            "connect_args": {
                "connect_timeout": 5,
                "options": "-c timezone=UTC -c statement_timeout=30000",
            },
        },
        # Rate limits
        "RATELIMIT_DEFAULT": env.get("RATELIMIT_DEFAULT", "300 per minute"),
        "RATELIMIT_STORAGE_URI": env.get("RATELIMIT_STORAGE_URI", "memory://"),
        "RATELIMIT_HEADERS_ENABLED": True,
        # Without Redis the API keeps working. Each server process then counts by
        # itself, and goes back to Redis when it returns.
        "RATELIMIT_IN_MEMORY_FALLBACK_ENABLED": True,
        "RATELIMIT_SWALLOW_ERRORS": True,
        # API documentation
        "API_TITLE": "Clayox ERP API",
        "API_VERSION": "1.0",
        "OPENAPI_VERSION": "3.0.3",
        "API_SPEC_OPTIONS": {
            "security": [{"bearerAuth": []}],
            "components": {"securitySchemes": {
                "bearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"},
            }},
        },
    }
    if config["RATELIMIT_STORAGE_URI"].startswith("redis"):
        # A silent Redis must not hold up requests.
        config["RATELIMIT_STORAGE_OPTIONS"] = {
            "socket_connect_timeout": 1, "socket_timeout": 1, "retry": Retry(NoBackoff(), 0),
        }
    if app_env != "production":
        config |= {
            "OPENAPI_URL_PREFIX": "/api",
            "OPENAPI_JSON_PATH": "openapi.json",
            "OPENAPI_SWAGGER_UI_PATH": "/docs",
            "OPENAPI_SWAGGER_UI_URL": "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/",
        }
    else:
        _check_production(config, env)
    return config


def _check_production(config: dict, env) -> None:
    problems = []
    if config["SECRET_KEY"] == DEV_SECRET or len(config["SECRET_KEY"]) < 32:
        problems.append("SECRET_KEY must be set to 32 or more random characters")
    if not env.get("ENCRYPTION_KEYS"):
        problems.append("ENCRYPTION_KEYS must hold a key for bank details")
    if config["RATELIMIT_STORAGE_URI"].startswith("memory"):
        problems.append("RATELIMIT_STORAGE_URI must point to Redis")
    if not config["FRONTEND_URL"].startswith("https://"):
        problems.append("FRONTEND_URL must be the https address of the web app")
    if not env.get("STORAGE_DIR"):
        problems.append("STORAGE_DIR must name a folder that is backed up")
    if not config["APP_DB_ROLE"]:
        problems.append("APP_DB_ROLE must name the limited database role")
    if config["SQLALCHEMY_DATABASE_URI"] == config["MIGRATION_DATABASE_URI"]:
        problems.append("MIGRATION_DATABASE_URL must be set, using the owner role")
    if problems:
        raise ConfigError("Unsafe production settings: " + "; ".join(problems))
