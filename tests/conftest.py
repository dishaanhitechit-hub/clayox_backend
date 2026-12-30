"""Every run rebuilds the test database through the real migrations."""
import os
import tempfile

import pytest
from dotenv import load_dotenv
from flask_migrate import downgrade, upgrade
from sqlalchemy import create_engine, delete, make_url

load_dotenv()
os.environ["APP_ENV"] = "testing"
# Tests reset the counters, so they must not use the running app's Redis.
os.environ["RATELIMIT_STORAGE_URI"] = "memory://"
_storage = tempfile.TemporaryDirectory(prefix="clayox-test-")
os.environ["STORAGE_DIR"] = _storage.name

from app import create_app  # noqa: E402
from app.extensions import db, limiter  # noqa: E402


@pytest.fixture(scope="session")
def app():
    app = create_app()
    for key in ("SQLALCHEMY_DATABASE_URI", "MIGRATION_DATABASE_URI"):
        name = make_url(app.config[key]).database
        assert "test" in name, f"Refusing to reset database '{name}'"
    with app.app_context():
        downgrade(revision="base")
        upgrade()
    return app


@pytest.fixture(autouse=True)
def fresh_rate_limits(request):
    yield
    if "app" in request.fixturenames:
        with request.getfixturevalue("app").app_context():
            limiter.reset()


@pytest.fixture
def ctx(app):
    """App context with a clean outbox. Audit rows cannot be deleted, by design."""
    from app.models.outbox_event import OutboxEvent

    with app.app_context():
        db.session.execute(delete(OutboxEvent))
        db.session.commit()
        yield app
        db.session.rollback()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture(scope="session")
def owner_engine(app):
    engine = create_engine(app.config["MIGRATION_DATABASE_URI"])
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def root(app):
    from tests.helpers import super_admin
    return super_admin(app)


@pytest.fixture(scope="session")
def acme(app, root):
    from tests.helpers import company
    return company(app, root)


@pytest.fixture(scope="session")
def other(app, root):
    from tests.helpers import company
    return company(app, root)
