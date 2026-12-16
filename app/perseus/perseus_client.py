import logging
from typing import Any

import httpx

from app.core.settings import settings

logger = logging.getLogger(__name__)


class PerseusResponse:
    def __init__(
        self,
        status_code: int,
        data: Any,
        content: bytes | None = None,
        headers: dict[str, str] | None = None,
    ):
        self.status_code = status_code
        self.data = data
        self.content = content
        self.headers = headers or {}


async def call_perseus_api(
    path: str,
    method: str,
    username: str | None = None,
    person_oid: str | None = None,
    data: Any = None,
    content: bytes | None = None,
    content_type: str | None = None,
) -> PerseusResponse:
    """
    Call the PERSEUS API with the given path, method, username, PERSEUS Person oid and optional data.

    Args:
        path: API endpoint path
        method: HTTP method (currently only GET, POST, DELETE are supported)
        username: Username for authentication (deprecated, use person_oid instead)
        person_oid: Person OID for authentication
        data: JSON data to send (mutually exclusive with content)
        content: Raw bytes content to send (mutually exclusive with data)
        content_type: Content-Type header for raw content

    Raises:
        ValueError: If both content and data are provided, or if method is unsupported
    """

    if method not in ["GET", "POST", "DELETE"]:
        raise ValueError("Unsupported HTTP method.")

    if content is not None and data is not None:
        raise ValueError("Provide either content or data, not both.")

    header_data = {
        "User-Agent": "perseus-gateway",
        "Perseus-Token": settings.perseus_api_token,
    }

    # DEPRECATED: Use the Person OID instead of the username
    if username:
        header_data["Perseus-User"] = username

    if person_oid:
        header_data["Perseus-Person-OID"] = person_oid

    if content is not None:
        payload_summary = f"bytes={len(content)}"
    elif isinstance(data, dict):
        payload_summary = f"keys={list(data.keys())}"
    else:
        payload_summary = f"type={type(data).__name__}"

    logger.debug(
        "Calling PERSEUS API [%s] %s for user '%s' (%s)",
        method,
        path,
        username,
        payload_summary,
    )

    perseus_response = None
    base_url = settings.perseus_base_url.rstrip("/")
    path = path.lstrip("/")

    timeout = httpx.Timeout(settings.perseus_request_timeout)

    async with httpx.AsyncClient(timeout=timeout) as client:
        if method == "GET":
            perseus_response = await client.get(
                f"{base_url}/{path}",
                headers=header_data,
                params=data,
            )
        else:
            request_kwargs: dict = {"headers": header_data}
            if content is not None:
                if content_type:
                    header_data["Content-Type"] = content_type
                request_kwargs["content"] = content
            else:
                request_kwargs["json"] = data

            perseus_response = await client.request(
                method,
                f"{base_url}/{path}",
                **request_kwargs,
            )
    if perseus_response is None:
        raise ValueError("No response from PERSEUS API.")

    logger.debug(
        "PERSEUS API [%s] %s returned status %s",
        method,
        path,
        perseus_response.status_code,
    )

    if perseus_response.status_code >= 400:
        logger.warning(
            "PERSEUS API [%s] %s responded with error status %s: %s",
            method,
            path,
            perseus_response.status_code,
            perseus_response.text,
        )

    try:
        response_data = perseus_response.json()
    except (ValueError, TypeError):
        response_data = perseus_response.text

    return PerseusResponse(
        status_code=perseus_response.status_code,
        data=response_data,
        content=perseus_response.content,
        headers=dict(perseus_response.headers),
    )
