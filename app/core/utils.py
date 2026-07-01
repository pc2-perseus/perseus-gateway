import hashlib
import logging
from fastapi import Request
from pathlib import Path
from typing import Union

from app.auth.session_manager import get_username_from_session
from app.core.db import db_session

logger = logging.getLogger(__name__)


def get_real_ip(request: Request):
    """
    Extract the real client IP address from the request, considering possible proxies.
    """
    # Try X-Forwarded-For first (standard proxy header)
    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()

    # Try X-Real-IP (nginx)
    real_ip = request.headers.get("X-Real-IP")
    if real_ip:
        return real_ip.strip()

    # Fallback to direct client
    return request.client.host if request.client else None


def get_username_or_ip(request: Request) -> str:
    """
    Determine the rate limiting domain based on user authentication status.
    Falls back to IP-based rate limiting if username cannot be determined.
    """

    try:
        with db_session() as db:
            username = get_username_from_session(request, db)

            if username:
                return username
    except Exception as e:
        logger.debug(
            f"Error getting username from session during rate limit check: {e}"
        )

    # Fallback to IP-based rate limiting
    user_ip = get_real_ip(request)

    if user_ip:
        # create sha256 hash of the user IP for privacy
        return hashlib.sha256(user_ip.encode()).hexdigest()
    else:
        return "No-IP-Found"


def resolve_config_path(config_path: Union[str, Path]) -> Path:
    """
    Resolve a configuration path to an absolute path.

    Args:
        config_path: The path to resolve, either as a string or Path object.

    Returns:
        The absolute path to the configuration file.
    """
    if isinstance(config_path, str):
        config_path = Path(config_path)

    if not config_path.is_absolute():
        # Use the project root as the base directory
        project_root = Path(__file__).resolve().parents[2]
        config_path = project_root / config_path
    return config_path
