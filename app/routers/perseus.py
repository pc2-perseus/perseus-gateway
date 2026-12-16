import logging
from json import JSONDecodeError

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from fastapi_cache import FastAPICache
from fastapi_cache.decorator import cache

from app import perseus
from app.auth.session_manager import (
    get_perseus_person_oid_from_session,
    get_username_from_session,
)
from app.core.cache import ProxyResponseCoder, get_cache_namespace
from app.core.db import db_session
from app.core.ratelimiting import get_rate_limiter
from app.core.settings import settings

router = APIRouter(prefix="/perseus", tags=["PERSEUS"])


limiter = get_rate_limiter()


@router.get("/allowed-endpoints")
@cache(expire=3600)
async def allowed_endpoints():
    return perseus.get_allowed_endpoints()


@router.get("/{perseus_path:path}", response_model=None)
@cache(coder=ProxyResponseCoder, namespace="proxy-response-v1")
async def perseus_proxy_get(
    perseus_path: str, request: Request
) -> dict | str | Response:
    """GET requests are cached and bypass rate limiting for cached responses."""
    return await _perseus_proxy_impl(perseus_path, request)


@router.post("/{perseus_path:path}", response_model=None)
@router.delete("/{perseus_path:path}", response_model=None)
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
async def perseus_proxy_write(
    perseus_path: str, request: Request
) -> dict | str | Response:
    """POST/DELETE requests are rate limited and modify data."""
    return await _perseus_proxy_impl(perseus_path, request)


async def _perseus_proxy_impl(
    perseus_path: str, request: Request
) -> dict | str | Response:
    logging.debug(
        f"Proxying request to PERSEUS path: [{request.method}] {perseus_path}"
    )

    if not perseus.is_endpoint_allowed(perseus_path, request.method):
        logging.warning(
            f"Attempt to access disallowed PERSEUS endpoint: [{request.method}] {perseus_path}"
        )
        raise HTTPException(status_code=403, detail="Endpoint not allowed.")

    with db_session() as db:
        # Check if this endpoint requires login
        if perseus.endpoint_requires_login(perseus_path, request.method):
            # DEPRECATED: Use get_perseus_person_oid_from_session instead
            username = get_username_from_session(request, db)

            person_oid = get_perseus_person_oid_from_session(request, db)
            if not person_oid:
                raise HTTPException(status_code=401, detail="User not authenticated.")
        else:
            # Endpoint does not require login, but get person_oid if available
            person_oid = get_perseus_person_oid_from_session(request, db)
            # DEPRECATED: Use get_perseus_person_oid_from_session instead
            username = get_username_from_session(request, db)

    cache_namespace = get_cache_namespace(request, username=username)
    logging.debug(
        "Authenticated user '%s' resolved to cache namespace '%s'",
        username,
        cache_namespace,
    )

    request_data = None
    request_content = None
    request_content_type = request.headers.get("content-type")
    if request.method == "POST" or request.method == "DELETE":
        logging.debug(f"Reading request body for [{request.method}] {perseus_path}")
        if request_content_type and "application/json" in request_content_type.lower():
            try:
                request_data = await request.json()
            except JSONDecodeError:
                logging.warning(
                    "Invalid JSON request body for [%s] %s with content type '%s'",
                    request.method,
                    perseus_path,
                    request_content_type,
                )
                raise HTTPException(
                    status_code=400, detail="Invalid JSON request body."
                )

            if isinstance(request_data, dict):
                logging.debug(
                    "Request body keys for [%s] %s: %s",
                    request.method,
                    perseus_path,
                    list(request_data.keys()),
                )
            else:
                logging.debug(
                    "Request body type for [%s] %s: %s",
                    request.method,
                    perseus_path,
                    type(request_data).__name__,
                )
        else:
            request_content = await request.body()
            logging.debug(
                "Forwarding raw request body for [%s] %s with content type '%s' (%d bytes)",
                request.method,
                perseus_path,
                request_content_type,
                len(request_content),
            )

        logging.debug(
            f"Clearing cache for user '{username}' and cache namespace '{get_cache_namespace(request)}'"
        )
        cleared_cache_items = await FastAPICache.clear(
            namespace=f"{get_cache_namespace(request)}:"
        )
        logging.info(f"Cleared {cleared_cache_items} cache items")
    elif request.method == "GET":
        # for GET requests, get the query parameters
        request_data = list(request.query_params.multi_items())

    perseus_response = await perseus.call_perseus_api(
        path=perseus_path,
        method=request.method,
        username=username,
        person_oid=person_oid,
        data=request_data,
        content=request_content,
        content_type=request_content_type if request.method != "GET" else None,
    )

    logging.debug(
        "PERSEUS API responded with status %s for user '%s' on [%s] %s",
        perseus_response.status_code,
        username,
        request.method,
        perseus_path,
    )

    if perseus_response.status_code >= 400:
        logging.error(
            "PERSEUS API error %s for user '%s' on [%s] %s: %s",
            perseus_response.status_code,
            username,
            request.method,
            perseus_path,
            perseus_response.data,
        )
        raise HTTPException(
            status_code=perseus_response.status_code,
            detail=perseus_response.data,
        )

    upstream_headers = getattr(perseus_response, "headers", {})
    content_type = upstream_headers.get("content-type", "")
    media_type = content_type.split(";", 1)[0].strip().lower()
    is_json = media_type == "application/json" or media_type.endswith("+json")
    if content_type and not is_json:
        # httpx already decompresses the body. Let Response compute its length;
        # forwarding Content-Encoding or the upstream length would corrupt it.
        headers = {
            name: value
            for name, value in upstream_headers.items()
            if name in {"content-type", "content-disposition", "content-language"}
        }
        return Response(
            content=perseus_response.content,
            status_code=perseus_response.status_code,
            headers=headers,
        )

    return perseus_response.data
