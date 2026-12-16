import logging
import json
from typing import Any, Optional
from sqlalchemy.orm import Session as OrmSession
from urllib.parse import urlencode
from fastapi_cache.decorator import cache

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from authlib.integrations.starlette_client import OAuth
from authlib.integrations.base_client.errors import (
    OAuthError,
    MismatchingStateError,
    InvalidTokenError,
)
from httpx import ConnectError, TimeoutException
from pydantic import BaseModel
from starlette.requests import Request
from starlette.responses import RedirectResponse

from app.auth.keycloak import (
    get_keycloak_admin_access_token,
    get_keycloak_idp_instances,
    get_keycloak_user,
    unlink_keycloak_identity,
    get_linked_providers_for_user,
)
from app.auth.login_options import (
    LDAP_LOGIN_IDENTIFIER,
    get_login_options,
    LoginOptions,
)
from app.auth.provision_perseus_user import provision_perseus_user
from app.auth.consolidate_keycloak_user import consolidate_if_needed
from app.auth.session_manager import (
    SESSION_ID_SESSION_KEY,
    clear_request_session,
    create_session,
    get_id_token_from_session,
    get_keycloak_user_id_from_session,
    get_perseus_person_oid_from_session,
    get_sesssion_id_from_cookie,
    invalidate_session,
    validate_session,
)
from app.core.db import get_db

from app.core.ratelimiting import get_rate_limiter
from app.core.settings import settings

logger = logging.getLogger(__name__)

oauth = OAuth()
oauth.register(
    name="keycloak",
    client_id=settings.keycloak_client_id,
    client_secret=settings.keycloak_client_secret,
    server_metadata_url=f"{settings.keycloak_url}/realms/{settings.keycloak_realm}/.well-known/openid-configuration",
    client_kwargs={
        "scope": "openid email profile",
        "token_endpoint_auth_method": "client_secret_basic",
    },
)


router = APIRouter(prefix="/auth", tags=["Authentication"])
limiter = get_rate_limiter()


class UnlinkRequest(BaseModel):
    provider: str


class ValidateResponse(BaseModel):
    authenticated: bool
    username: Optional[str] = None
    perseus_oid: Optional[str] = None


class MeResponse(BaseModel):
    perseus_oid: str


def _get_authenticated_session_user(request: Request, db: OrmSession) -> dict[str, Any]:
    session_id = get_sesssion_id_from_cookie(request)
    if not session_id:
        raise HTTPException(status_code=401, detail="User not authenticated.")

    perseus_person_oid = get_perseus_person_oid_from_session(request, db)
    if not perseus_person_oid:
        clear_request_session(request)
        raise HTTPException(status_code=401, detail="User not authenticated.")

    return {
        "session_id": session_id,
        "perseus_person_oid": perseus_person_oid,
    }


def _profile_redirect_url(**params: str) -> str:
    base_url = settings.andromeda_url.rstrip("/")
    profile_path = settings.andromeda_profile_path
    if not profile_path.startswith("/"):
        profile_path = f"/{profile_path}"

    target = f"{base_url}{profile_path}"
    if params:
        return f"{target}?{urlencode(params)}"
    return target


def _get_link_provider_from_action(kc_action: str | None) -> str | None:
    if not kc_action or not kc_action.startswith("idp_link:"):
        return None
    _, _, provider = kc_action.partition(":")
    return provider or None


def _sanitize_keycloak_error_for_log(error: str | None) -> str:
    safe_errors = {
        "access_denied",
        "account_selection_required",
        "consent_required",
        "identity_provider_error",
        "identity_provider_login_failure",
        "identity_provider_not_found",
        "interaction_required",
        "invalid_request",
        "invalid_scope",
        "login_required",
        "server_error",
        "temporarily_unavailable",
        "unauthorized_client",
        "unsupported_response_type",
    }
    if error in safe_errors:
        return error
    return "redacted" if error else "not provided"


def _require_keycloak_user_id_from_session(db: OrmSession, session_id: str) -> str:
    keycloak_user_id = get_keycloak_user_id_from_session(db, session_id)
    if not isinstance(keycloak_user_id, str) or not keycloak_user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current session does not contain a Keycloak user id.",
        )
    return keycloak_user_id


def _keycloak_error_detail(response: httpx.Response) -> Any:
    try:
        data = response.json()
    except json.JSONDecodeError:
        return response.text or "Keycloak request failed."
    return data or "Keycloak request failed."


async def _unlink_keycloak_federated_identity(
    user_id: str, provider: str, access_token: str
) -> dict[str, str]:
    unlink_result = await unlink_keycloak_identity(user_id, provider, access_token)

    if unlink_result:
        return {"detail": "Identity unlinked."}
    else:
        logger.error("Keycloak identity unlink failed.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service unavailable. Please try again later.",
        )


@router.post("/login")
@router.get("/login")
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
async def login(request: Request, kc_idp_hint: str | None = None) -> RedirectResponse:
    if settings.login_options.upper() != "KEYCLOAK":
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Currently only Keycloak is supported as an authentication provider.",
        )

    redirect_uri = request.url_for("auth_callback")

    logger.debug(f"Login with IDP hint: {kc_idp_hint}, redirect URI: {redirect_uri}")
    request.session["login_idp_hint"] = kc_idp_hint

    authorize_params = (
        {"kc_idp_hint": kc_idp_hint}
        if kc_idp_hint and kc_idp_hint != LDAP_LOGIN_IDENTIFIER
        else {}
    )

    return await oauth.keycloak.authorize_redirect(
        request, redirect_uri, **authorize_params
    )


@router.get("/callback", name="auth_callback")
@limiter.limit(f"{settings.rate_limit_per_minute * 3}/minute")
async def callback(
    request: Request, db: OrmSession = Depends(get_db)
) -> RedirectResponse:
    link_provider = _get_link_provider_from_action(
        request.query_params.get("kc_action")
    )
    link_status = request.query_params.get("kc_action_status")

    if link_provider:
        _get_authenticated_session_user(request, db)
        if link_status != "success":
            state = request.query_params.get("state")
            if state:
                await oauth.keycloak.framework.clear_state_data(request.session, state)

            if link_status == "cancelled":
                return RedirectResponse(
                    url=_profile_redirect_url(link_error="cancelled")
                )

            keycloak_error = _sanitize_keycloak_error_for_log(
                request.query_params.get("error")
            )
            logger.warning(
                "Keycloak identity link failed for provider '%s' (error: %s)",
                link_provider,
                keycloak_error,
            )
            return RedirectResponse(url=_profile_redirect_url(link_error="failed"))

    try:
        # Steps 1-4 all happen in this single line:
        # - extracts the code from the query parameter
        # - validates the state against the session
        # - exchanges the code for tokens (server-to-server)
        # - validates the ID token (signature, issuer, audience, expiry, nonce)
        token = await oauth.keycloak.authorize_access_token(request)

        # Step 5: Read claims from the ID token
        userinfo = token.get("userinfo")

        # Step 6: Write to the session
        # request.session["user"] = {
        #     "sub": userinfo["sub"],
        #     "username": userinfo.get("preferred_username"),
        #     "first_name": userinfo.get("given_name"),
        #     "last_name": userinfo.get("family_name"),
        #     "email": userinfo.get("email"),
        # }

        if link_provider:
            return RedirectResponse(url=_profile_redirect_url(link_status="success"))

        # User provisioning
        try:
            ldap_id = userinfo.get("ldap_id")
            is_username_safe_login = (
                isinstance(ldap_id, str)
                and bool(ldap_id.strip())
                and LDAP_LOGIN_IDENTIFIER.casefold()
                == settings.username_safe_idp.casefold()
            )
            preferred_username = userinfo.get("preferred_username")
            person_oid = await provision_perseus_user(
                sub=userinfo.get("sub"),
                first_name=userinfo.get("given_name"),
                last_name=userinfo.get("family_name"),
                email=userinfo.get("email"),
                username=(
                    preferred_username
                    if is_username_safe_login
                    and isinstance(preferred_username, str)
                    and preferred_username
                    else None
                ),
                idp_name=LDAP_LOGIN_IDENTIFIER if is_username_safe_login else None,
            )
        except (ConnectError, TimeoutException) as e:
            logger.error(f"PERSEUS unreachable during user provisioning: {e}")
            raise HTTPException(status_code=503, detail="PERSEUS unavailable")

        if person_oid is not None:
            if settings.keycloak_consolidate_ldap_accounts:
                original_hint = request.session.pop("login_idp_hint", None)
                if await consolidate_if_needed(userinfo.get("sub"), person_oid):
                    old_session_id = get_sesssion_id_from_cookie(request)
                    if old_session_id:
                        invalidate_session(db, old_session_id)
                    clear_request_session(request)
                    login_url = request.url_for("login")
                    if original_hint and original_hint != LDAP_LOGIN_IDENTIFIER:
                        login_url = (
                            f"{login_url}?{urlencode({'kc_idp_hint': original_hint})}"
                        )
                    return RedirectResponse(url=str(login_url))
            db_session = create_session(
                db,
                person_oid,
                id_token=token.get("id_token"),
                keycloak_user_id=userinfo.get("sub"),
            )
            request.session[SESSION_ID_SESSION_KEY] = db_session.session_id
            response = RedirectResponse(url=settings.andromeda_url)
            return response
        else:
            raise HTTPException(status_code=500, detail="Failed to provision user")

    except MismatchingStateError:
        client_host = request.client.host if request.client else "unknown"
        logger.warning(
            f"CSRF state mismatch on callback from {client_host} "
            f"(User-Agent: {request.headers.get('user-agent', 'unknown')})"
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid state parameter. Please try logging in again.",
        )

    except (OAuthError, InvalidTokenError) as e:
        logger.error(f"Token validation failed: {e}")
        error_url = (
            _profile_redirect_url(link_error="authentication_failed")
            if link_provider
            else f"{settings.andromeda_url}?error=authentication_failed"
        )
        return RedirectResponse(url=error_url)

    except (ConnectError, TimeoutException) as e:
        logger.error(f"Keycloak unreachable during token exchange: {e}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service unavailable. Please try again later.",
        )


async def _keycloak_backchannel_logout(id_token: Optional[str]) -> None:
    logout_url = f"{settings.keycloak_url}/realms/{settings.keycloak_realm}/protocol/openid-connect/logout"
    data: dict[str, str] = {
        "client_id": settings.keycloak_client_id,
        "client_secret": settings.keycloak_client_secret,
    }
    if id_token:
        data["id_token_hint"] = id_token
    try:
        async with httpx.AsyncClient() as client:
            await client.post(logout_url, data=data, timeout=5.0)
    except Exception as e:
        logger.warning(f"Keycloak backchannel logout failed (non-fatal): {e}")


@router.get("/logout")
@limiter.limit(f"{settings.rate_limit_per_minute * 3}/minute")
async def logout(
    request: Request,
    background_tasks: BackgroundTasks,
    db: OrmSession = Depends(get_db),
):
    session_id = get_sesssion_id_from_cookie(request)
    if not session_id:
        raise HTTPException(status_code=401, detail="User not authenticated.")

    id_token = get_id_token_from_session(db, session_id)
    clear_request_session(request)
    invalidate_session(db, session_id)
    background_tasks.add_task(_keycloak_backchannel_logout, id_token)
    return {"detail": "Logged out."}


@router.get("/validate", response_model=ValidateResponse)
@limiter.limit(f"{settings.rate_limit_per_minute * 3}/minute")
@cache(expire=settings.validate_cache_seconds)
async def validate(request: Request, db: OrmSession = Depends(get_db)):
    """
    Validate the current session via the session cookie.
    Returns 401 if not authenticated.
    Cached for 5 seconds to reduce rate limiting pressure on repeated page reloads.
    """

    session_id = get_sesssion_id_from_cookie(request)
    if not session_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        )
    db_session = validate_session(db, session_id)

    if not db_session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        )

    return ValidateResponse(
        authenticated=True,
        perseus_oid=db_session.perseus_person_oid,
    )


@router.get("/me", response_model=MeResponse)
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
@cache(expire=settings.validate_cache_seconds)
async def me(request: Request, db: OrmSession = Depends(get_db)) -> MeResponse:
    session_id = get_sesssion_id_from_cookie(request)
    if not session_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        )
    db_session = validate_session(db, session_id)
    if not db_session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        )
    return MeResponse(perseus_oid=db_session.perseus_person_oid)


@router.get("/link")
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
async def link(
    request: Request, kc_idp_hint: str, db: OrmSession = Depends(get_db)
) -> RedirectResponse:
    _get_authenticated_session_user(request, db)

    if kc_idp_hint == LDAP_LOGIN_IDENTIFIER:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="LDAP login cannot be linked.",
        )

    access_token = await get_keycloak_admin_access_token()
    providers = await get_keycloak_idp_instances(access_token)
    if not any(provider.get("alias") == kc_idp_hint for provider in providers):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Identity provider not found.",
        )

    redirect_uri = (
        settings.andromeda_url + settings.fastapi_root_path + "/auth/callback"
    )
    kc_action = f"idp_link:{kc_idp_hint}"

    logger.debug(
        "Starting Keycloak account-link flow for provider '%s' with redirect URI '%s'",
        kc_idp_hint,
        redirect_uri,
    )

    return await oauth.keycloak.authorize_redirect(
        request, redirect_uri, kc_action=kc_action
    )


@router.post("/unlink")
@router.delete("/unlink")
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
async def unlink(
    request: Request,
    payload: UnlinkRequest | None = None,
    kc_idp_hint: str | None = None,
    db: OrmSession = Depends(get_db),
):
    current_user = _get_authenticated_session_user(request, db)
    provider = payload.provider if payload else kc_idp_hint
    if not provider:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Missing identity provider.",
        )
    if provider == LDAP_LOGIN_IDENTIFIER:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The LDAP login cannot be unlinked.",
        )

    keycloak_user_id = _require_keycloak_user_id_from_session(
        db, current_user["session_id"]
    )
    access_token = await get_keycloak_admin_access_token()
    keycloak_user = await get_keycloak_user(keycloak_user_id, access_token)
    linked_providers = await get_linked_providers_for_user(
        keycloak_user_id, access_token
    )

    provider_is_linked = any(
        identity.get("identityProvider") == provider for identity in linked_providers
    )
    another_provider_is_linked = any(
        identity.get("identityProvider") != provider for identity in linked_providers
    )
    if (
        provider_is_linked
        and not keycloak_user.get("federationLink")
        and not another_provider_is_linked
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot unlink the last login method.",
        )

    return await _unlink_keycloak_federated_identity(
        keycloak_user_id, provider, access_token
    )


@router.get("/linked-providers")
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
@cache(expire=settings.validate_cache_seconds)
async def linked_providers(request: Request, db: OrmSession = Depends(get_db)):
    current_user = _get_authenticated_session_user(request, db)
    keycloak_user_id = _require_keycloak_user_id_from_session(
        db, current_user["session_id"]
    )
    access_token = await get_keycloak_admin_access_token()

    keycloak_user = await get_keycloak_user(keycloak_user_id, access_token)
    linked_providers = await get_linked_providers_for_user(
        keycloak_user_id, access_token
    )
    if keycloak_user.get("federationLink"):
        linked_providers.append({"identityProvider": LDAP_LOGIN_IDENTIFIER})

    return linked_providers


@router.get("/login-options", response_model=LoginOptions)
async def get_options():
    """
    Return available authentication providers
    """
    try:
        return await get_login_options()
    except Exception:
        raise HTTPException(status_code=404)
