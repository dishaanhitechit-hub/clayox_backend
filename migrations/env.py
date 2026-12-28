"""Runs migrations as the owner role, not as the limited app role."""
from alembic import context
from flask import current_app
from sqlalchemy import create_engine, pool

from app.extensions import db


def run_migrations() -> None:
    engine = create_engine(
        current_app.config["MIGRATION_DATABASE_URI"], poolclass=pool.NullPool
    )
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=db.metadata,
            compare_server_default=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    context.configure(
        url=current_app.config["MIGRATION_DATABASE_URI"],
        target_metadata=db.metadata,
        literal_binds=True,
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    run_migrations()
