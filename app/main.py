from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI
from fastapi_cache import FastAPICache
from fastapi_cache.backends.inmemory import InMemoryBackend
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware

from app.core.cache import request_user_key_builder
from app.core.ratelimiting import get_rate_limiter
from app.routers import auth, healthcheck, perseus, http_status
from app.core.settings import settings
from app.core.db import init_db


# Define the lifespan event to initialize the cache and database. It will run on the startup of the app.
@asynccontextmanager
async def lifespan(_: FastAPI):
    FastAPICache.init(
        InMemoryBackend(),
        prefix="perseus-gateway-cache",
        key_builder=request_user_key_builder,
        expire=settings.cache_expire_seconds,
    )
    init_db()
    yield


logging.basicConfig(
    level=logging.DEBUG,
)

# If not set, default to `/gateway` to preserve previous behavior.
# root_path = os.getenv("FASTAPI_ROOT_PATH", "/gateway")
app = FastAPI(
    root_path=settings.fastapi_root_path,
    title="PERSEUS Gateway Service",
    description="API Gateway for the PERSEUS system.",
    license_info={
        "name": "MIT License",
        "identifier": "MIT",
        "url": "https://github.com/pc2-perseus/perseus/blob/main/LICENSE",
    },
    lifespan=lifespan,
)

app.state.limiter = get_rate_limiter()

app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret_key,
    session_cookie=settings.session_cookie_name,
    https_only=settings.session_cookie_secure,
    same_site=settings.session_cookie_samesite,
    max_age=settings.session_ttl_seconds,
    domain=settings.session_cookie_domain,
)


@app.get("/", tags=["General"])
def root():
    """
    Root endpoint returning an empty string to see if the service is reachable.
    """
    return ""


# add routers
app.include_router(healthcheck.router)
app.include_router(auth.router)
app.include_router(perseus.router)
app.include_router(http_status.router)

if settings.andromeda_url is not None:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.andromeda_url],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
