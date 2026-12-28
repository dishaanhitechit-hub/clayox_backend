from app.core.authentication import password_links
from app.core.event_engine import subscribe
from app.core.notification_engine.email import send_email
from app.modules.auth import repository
from app.modules.auth.service import RESET_REQUESTED


@subscribe(RESET_REQUESTED)
def send_reset_link(event):
    """The link is made here, so its token is never stored in the outbox."""
    user = repository.user_by_email(event.payload["email"])
    if user is None or not user.is_active:
        return
    link = password_links.create(user, password_links.RESET_LIFETIME)
    send_email(user.email, "Choose a new Clayox password",
               f"Open this link within one hour: {link['url']}")
