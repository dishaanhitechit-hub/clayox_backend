"""PostgreSQL itself keeps companies apart, even when a query forgets to."""
import uuid

import pytest
from flask import g
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.core.tenant_management import scope
from app.extensions import db
from app.models.company import Company
from app.models.department import Department
from app.models.membership import CompanyMembership
from app.models.project import Project


@pytest.fixture
def as_company(app, acme):
    """A database session that works for one company, with no filters in code."""
    with app.test_request_context():
        scope.set_scope([acme.id], uuid.uuid4())
        yield acme
        db.session.rollback()


def companies_in(model):
    return {str(value) for value in db.session.scalars(select(model.company_id))}


def test_unfiltered_queries_return_only_the_scoped_company(as_company, other):
    assert companies_in(Project) == companies_in(CompanyMembership) == {as_company.id}
    assert [str(i) for i in db.session.scalars(select(Company.id))] == [as_company.id]
    assert db.session.get(Project, uuid.UUID(other.project["id"])) is None


def test_other_companies_rows_cannot_be_written(as_company, other):
    changed = db.session.execute(
        text("UPDATE projects SET name = 'x' WHERE company_id = :id"), {"id": other.id})
    assert changed.rowcount == 0
    db.session.add(Department(company_id=uuid.UUID(other.id), name="x"))
    with pytest.raises(DBAPIError, match="row-level security"):
        db.session.flush()


def test_a_request_without_a_scope_sees_nothing(app, acme):
    with app.test_request_context():
        for model in (Project, Company, CompanyMembership):
            assert db.session.scalar(select(func.count()).select_from(model)) == 0


def test_scope_survives_commit_and_does_not_leak(app, acme, other):
    with app.test_request_context():
        scope.set_scope([acme.id], uuid.uuid4())
        assert companies_in(Project) == {acme.id}
        db.session.commit()
        assert companies_in(Project) == {acme.id}
        with scope.everything():
            assert {acme.id, other.id} <= companies_in(Project)
        assert companies_in(Project) == {acme.id}
        db.session.commit()
    with app.test_request_context():  # same pooled connection, new request
        assert "scope" not in g
        assert companies_in(Project) == set()


def test_every_table_with_a_company_is_protected(ctx):
    unprotected = db.session.scalars(text("""
        SELECT c.relname FROM pg_class c
        JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'company_id'
        WHERE c.relkind = 'r' AND c.relnamespace = 'public'::regnamespace
          AND NOT (c.relrowsecurity AND EXISTS (
              SELECT FROM pg_policy p WHERE p.polrelid = c.oid))
    """)).all()
    assert unprotected == [], "enable row-level security in the migration"


def test_app_role_cannot_turn_protection_off(ctx):
    with pytest.raises(DBAPIError):
        db.session.execute(text("ALTER TABLE projects DISABLE ROW LEVEL SECURITY"))
