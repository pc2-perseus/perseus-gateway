import secrets
from datetime import timedelta, datetime, timezone

from app.core.settings import settings


def generate_session_id() -> str:
    """
    Create a long, unguessable, URL-safe session ID.
    """
    return secrets.token_urlsafe(32)


def now_utc() -> datetime:
    """
    Current UTC datetime with tzinfo.
    """
    return datetime.now(timezone.utc)


def session_expiry_time(base: datetime | None = None) -> datetime:
    """
    Calculate the expiry timestamp for a session using config TTL.
    If base is given, add TTL to that; otherwise use current time.
    """
    if base is None:
        base = now_utc()
    return base + timedelta(seconds=settings.session_ttl_seconds)
