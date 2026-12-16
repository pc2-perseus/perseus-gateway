import logging
from base64 import b64decode, b64encode

from fastapi import Request
from fastapi.responses import Response
from fastapi_cache.coder import Coder, JsonCoder

from app.core.utils import get_username_or_ip


class ProxyResponseCoder(Coder):
    """Cache raw HTTP responses without decoding binary bodies as text."""

    @classmethod
    def encode(cls, value):
        if isinstance(value, Response):
            return JsonCoder.encode(
                {
                    "response": True,
                    "body": b64encode(value.body).decode("ascii"),
                    "status": value.status_code,
                    "headers": dict(value.headers),
                }
            )
        return JsonCoder.encode({"response": False, "data": value})

    @classmethod
    def decode(cls, value):
        payload = JsonCoder.decode(value)
        if payload["response"]:
            return Response(
                content=b64decode(payload["body"]),
                status_code=payload["status"],
                headers=payload["headers"],
            )
        return payload["data"]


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
