from datetime import UTC, datetime

from sqlalchemy import select, update

from app.extensions import db
from app.models.company import Company
from app.models.membership import CompanyMembership, ProjectMembership
from app.models.project import Project
from app.models.user import User
from app.models.user_session import UserSession


def user_by_email(email: str) -> User | None:
    return db.session.scalar(select(User).where(User.email == email))


def save_login(user: User, new_hash: str | None) -> None:
    # A direct UPDATE: two sign-ins at once must not conflict on row_version.
    values = {"last_login_at": datetime.now(UTC)}
    if new_hash:
        values["password_hash"] = new_hash
    db.session.execute(update(User).where(User.id == user.id).values(**values))


def active_sessions(user_id) -> list[UserSession]:
    return db.session.scalars(
        select(UserSession).where(
            UserSession.user_id == user_id, UserSession.revoked_at.is_(None),
            UserSession.expires_at > datetime.now(UTC),
        ).order_by(UserSession.refreshed_at.desc())
    ).all()


def active_memberships(user_id) -> list[tuple[CompanyMembership, Company]]:
    return db.session.execute(
        select(CompanyMembership, Company).join(CompanyMembership.company).where(
            CompanyMembership.user_id == user_id, CompanyMembership.is_active,
            Company.is_active,
        ).order_by(Company.name)
    ).all()


def member_projects(membership_ids) -> list[tuple]:
    return db.session.execute(
        select(ProjectMembership.membership_id, Project)
        .join(Project, Project.id == ProjectMembership.project_id)
        .where(ProjectMembership.membership_id.in_(membership_ids), Project.is_active)
        .order_by(Project.name)
    ).all()
