import logging

from fastapi import Request

from app.core.utils import get_username_or_ip


def request_user_key_builder(
    func,
    namespace: str = "",
    *,
    request: Request | None = None,
    **kwargs,
):
    if request is None:
        raise ValueError("Request is required for key builder")

    user_identifier = get_username_or_ip(request)

    # the namespace string comes with a trailing ":", so we can use it directly
    cache_key = namespace + ":".join(
        [
            user_identifier,
            request.method.lower(),
            request.url.path,
            repr(sorted(request.query_params.multi_items())),
        ]
    )

    logging.debug(f"Generated cache key: {cache_key}")

    return cache_key


def get_cache_namespace(request: Request, username: str | None = None) -> str:
    """
    Get cache namespace based on user information.

    Returns:
    str: Cache namespace string.
    """

    user_identifier = username or get_username_or_ip(request)
    logging.debug(
        "Resolved cache namespace '%s' (username_override=%s)",
        user_identifier,
        bool(username),
    )

    return f"{user_identifier}"
