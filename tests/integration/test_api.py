import json
import time
import uuid
from pathlib import Path

import pytest
from flask_smorest import Blueprint
from marshmallow import Schema, fields
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app import create_app
from app.common.errors import Conflict, ValidationError
from app.extensions import db, limiter


class ItemSchema(Schema):
    quantity = fields.Integer(required=True)
    rows = fields.List(fields.Nested(Schema.from_dict({"n": fields.Integer()})))


@pytest.fixture(scope="module")
def sample(app):
    """An app with endpoints that fail in each way we need to check."""
    from app import modules

    blp = Blueprint("sample", __name__, url_prefix="/api/sample")

    @blp.post("/items")
    @blp.arguments(ItemSchema)
    @blp.response(200, ItemSchema)
    def items(data):
        return data

    @blp.get("/conflict")
    def conflict():
        raise Conflict

    @blp.get("/invalid")
    def invalid():
        raise ValidationError(fields={"quantity": ["Too many."]})

    @blp.get("/crash")
    def crash():
        raise RuntimeError("secret detail")

    @blp.get("/constraint")
    def constraint():
        db.session.execute(text(
            "INSERT INTO outbox_events (id, event_type, payload, status) "
            "VALUES (gen_random_uuid(), 'x', '{}', 'WRONG')"
        ))

    original = modules.register_modules
    modules.register_modules = lambda api: api.register_blueprint(blp)
    try:
        app = create_app({"PROPAGATE_EXCEPTIONS": False})
    finally:
        modules.register_modules = original
    return app.test_client()


@pytest.mark.parametrize("path", [
    "/api/health", "/api/health/", "/api/health/ready", "/api/health/ready/",
])
def test_health(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert response.json == {"data": {"status": "ok"}}


def test_ready_reports_database_failure(client, monkeypatch):
    def fail(*args, **kwargs):
        raise OperationalError("SELECT 1", {}, Exception("host=private"))
    monkeypatch.setattr(db.session, "execute", fail)
    response = client.get("/api/health/ready")
    assert response.status_code == 503
    assert response.json["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert "private" not in response.text


def test_correlation_id_is_kept_when_valid_and_replaced_when_not(client):
    given = str(uuid.uuid4())
    assert client.get("/api/health", headers={"X-Correlation-Id": given}
                      ).headers["X-Correlation-Id"] == given
    replaced = client.get("/api/health", headers={"X-Correlation-Id": "bad"}
                          ).headers["X-Correlation-Id"]
    assert uuid.UUID(replaced)


def test_unknown_url_uses_the_error_format(client):
    response = client.get("/api/nothing")
    assert response.status_code == 404
    error = response.json["error"]
    assert error["code"] == "NOT_FOUND"
    assert error["correlation_id"] == response.headers["X-Correlation-Id"]


def test_wrong_method_keeps_allow_header(client):
    response = client.post("/api/health")
    assert response.status_code == 405
    assert "GET" in response.headers["Allow"]


def test_input_errors(sample):
    missing = sample.post("/api/sample/items", json={})
    assert missing.status_code == 422
    assert list(missing.json["error"]["fields"]) == ["quantity"]
    nested = sample.post("/api/sample/items", json={
        "quantity": "x", "rows": [{"n": 1}, {"n": "x"}]}).json["error"]["fields"]
    assert nested == {"quantity": ["Not a valid integer."],
                      "rows.1.n": ["Not a valid integer."]}
    assert sample.post("/api/sample/items", json=[]).json["error"]["fields"] == {
        "_schema": ["Invalid input type."]}
    # Unknown fields, such as a status sent by a client, are refused.
    extra = sample.post("/api/sample/items", json={"quantity": 1, "status": "APPROVED"})
    assert extra.status_code == 422
    broken = sample.post("/api/sample/items", data="{", content_type="application/json")
    assert broken.status_code == 400
    assert broken.json["error"]["code"] == "BAD_REQUEST"


def test_service_errors(sample):
    assert sample.get("/api/sample/conflict").json["error"]["code"] == "CONFLICT"
    invalid = sample.get("/api/sample/invalid")
    assert invalid.status_code == 422
    assert invalid.json["error"]["fields"] == {"quantity": ["Too many."]}


def test_unexpected_error_does_not_leak_details(sample):
    response = sample.get("/api/sample/crash")
    assert response.status_code == 500
    assert response.json["error"]["code"] == "SERVER_ERROR"
    assert "secret" not in response.text


def test_database_constraint_becomes_conflict(sample):
    response = sample.get("/api/sample/constraint")
    assert response.status_code == 409
    # Not CONFLICT, which tells the apps to offer a reload.
    assert response.json["error"]["code"] == "DATA_CONFLICT"
    assert "outbox" not in response.text


def test_rate_limit(sample):
    responses = [sample.get("/api/sample/conflict") for _ in range(301)]
    assert responses[299].status_code == 409
    limited = responses[300]
    assert limited.status_code == 429
    assert limited.json["error"]["code"] == "TOO_MANY_REQUESTS"
    assert limited.headers["Retry-After"]
    assert limited.json["error"]["message"] == "Too many attempts. Try again in 1 minute."
    assert sample.get("/api/health").status_code == 200  # health is never limited


def test_api_and_limits_survive_without_redis(app, monkeypatch):
    monkeypatch.setenv("RATELIMIT_STORAGE_URI", "redis://127.0.0.1:1/0")
    try:
        without = create_app()
        client = without.test_client()
        started = time.monotonic()
        bad = {"email": "nobody@example.com", "password": "wrong"}
        statuses = [client.post("/api/auth/login", json=bad).status_code for _ in range(11)]
        assert statuses == [401] * 10 + [429]
        assert time.monotonic() - started < 5
    finally:
        monkeypatch.undo()
        # The limiter is shared, so point it back. Otherwise it would leave its
        # backup counters at some moment during a later test.
        limiter.init_app(app)
        limiter._storage_dead = False


def test_contract_file_is_current(client):
    """The web and mobile apps are built against this file."""
    stored = json.loads((Path(__file__).parents[2] / "docs/openapi.json").read_text())
    assert stored == client.get("/api/openapi.json").json, "run: see README, API contract"


def test_openapi_describes_the_error_format(client):
    spec = client.get("/api/openapi.json").json
    assert "/api/health/ready" in spec["paths"]
    assert "ErrorResponse" in spec["components"]["schemas"]
    assert client.get("/api/docs").status_code == 200
