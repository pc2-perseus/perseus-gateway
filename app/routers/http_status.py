import logging
from urllib.parse import unquote
import httpx

from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi_cache.decorator import cache

from app.core.settings import settings
from app.core.ratelimiting import get_rate_limiter

router = APIRouter(prefix="/http-status", tags=["HTTP Status"])

logging.basicConfig(level=logging.DEBUG)
limiter = get_rate_limiter()


async def _probe_url_status(target_url: str) -> str:
    if not target_url.startswith("http://") and not target_url.startswith("https://"):
        target_url = "https://" + target_url
    time_out = getattr(settings, "http_status_timeout_seconds", 3)

    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=time_out) as client:
            resp = await client.head(target_url)
            if resp.status_code in (
                status.HTTP_405_METHOD_NOT_ALLOWED,
                status.HTTP_501_NOT_IMPLEMENTED,
            ):
                resp = await client.get(target_url)
            return resp.status_code
    except httpx.RequestError:
        logging.warning(f"Error probing the url: {target_url}")
        return status.HTTP_502_BAD_GATEWAY


@router.get("/{raw_target_url:path}")
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
@cache(namespace="http-status")
async def http_status(raw_target_url: str, request: Request) -> Response:
    """
    CORS-friendly endpoint that returns ONLY the HTTP status code
    of the given target URL and no response body.
    """
    target_url = unquote(raw_target_url)
    logging.debug(f"Checking HTTP status for target URL: {target_url!r}")

    if not target_url:
        raise HTTPException(status_code=400, detail="Target URL must not be empty")
    status_code = await _probe_url_status(target_url)

    return Response(status_code=status_code, content=b"")
