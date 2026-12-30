import pytest

from app.config import ConfigError, load_config

PRODUCTION = {
    "APP_ENV": "production",
    "SECRET_KEY": "x" * 40,
    "ENCRYPTION_KEYS": "A" * 43 + "=",
    "DATABASE_URL": "postgresql://app@db/clayox",
    "MIGRATION_DATABASE_URL": "postgresql://owner@db/clayox",
    "APP_DB_ROLE": "app",
    "RATELIMIT_STORAGE_URI": "redis://cache",
    "FRONTEND_URL": "https://erp.example.com",
    "STORAGE_DIR": "/srv/clayox",
}


def test_valid_production_settings():
    config = load_config(PRODUCTION)
    assert config["SQLALCHEMY_DATABASE_URI"] == "postgresql+psycopg://app@db/clayox"
    assert "OPENAPI_URL_PREFIX" not in config  # API docs are not public


@pytest.mark.parametrize("name", [
    "SECRET_KEY", "MIGRATION_DATABASE_URL", "APP_DB_ROLE", "RATELIMIT_STORAGE_URI",
    "FRONTEND_URL", "STORAGE_DIR", "ENCRYPTION_KEYS",
])
def test_production_refuses_missing_setting(name):
    env = {k: v for k, v in PRODUCTION.items() if k != name}
    with pytest.raises(ConfigError, match=name):
        load_config(env)


def test_short_production_secret_is_refused():
    with pytest.raises(ConfigError, match="SECRET_KEY"):
        load_config(PRODUCTION | {"SECRET_KEY": "short"})


def test_broken_encryption_key_is_refused_without_showing_it():
    with pytest.raises(ConfigError, match="ENCRYPTION_KEYS") as error:
        load_config(PRODUCTION | {"ENCRYPTION_KEYS": "not-a-key"})
    assert "not-a-key" not in str(error.value)


def test_database_url_is_required():
    with pytest.raises(ConfigError, match="DATABASE_URL"):
        load_config({"APP_ENV": "development"})


def test_unknown_environment_is_refused():
    with pytest.raises(ConfigError, match="APP_ENV"):
        load_config(PRODUCTION | {"APP_ENV": "prod"})
