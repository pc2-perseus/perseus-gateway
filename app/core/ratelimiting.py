from slowapi import Limiter

from app.core.utils import get_username_or_ip


def get_rate_limiter():
    limiter = Limiter(key_func=get_username_or_ip)
    return limiter
