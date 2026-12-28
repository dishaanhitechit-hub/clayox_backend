import click
from flask.cli import with_appcontext
from marshmallow import ValidationError as InvalidInput

from app.common.errors import ValidationError
from app.common.fields import Email
from app.core import audit_engine
from app.core.authentication import passwords
from app.extensions import db
from app.models.user import User
from app.modules.users import repository


@click.command("create-super-admin")
@click.option("--email", prompt=True)
@click.option("--name", prompt="Full name")
@click.password_option()
@with_appcontext
def create_super_admin(email, name, password):
    """Create the account that sets up companies."""
    try:
        email = Email().deserialize(email)
    except InvalidInput:
        raise click.ClickException("Not a valid email address.") from None
    if not name.strip() or len(name) > 150:
        raise click.ClickException("The name must have 1 to 150 characters.")
    if repository.by_email(email):
        raise click.ClickException("This email already has an account.")
    user = User(email=email, full_name=name.strip(), is_super_admin=True)
    try:
        passwords.check_rules(password, user)
    except ValidationError as error:
        raise click.ClickException(error.fields["password"][0]) from None
    user.password_hash = passwords.hash_password(password)
    db.session.add(user)
    db.session.flush()
    audit_engine.record("user.super_admin_created", "user", user.id)
    db.session.commit()
    click.echo(f"Super Admin {email} is ready.")
