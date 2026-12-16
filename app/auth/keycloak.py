import json
import logging
from typing import Any
from urllib.parse import quote

import httpx
from fastapi import HTTPException, status
from httpx import ConnectError, TimeoutException

from app.core.settings import settings

logger = logging.getLogger(__name__)


def _keycloak_error_detail(response: httpx.Response) -> Any:
    try:
        data = response.json()
    except json.JSONDecodeError:
        return response.text or "Keycloak request failed."
    return data or "Keycloak request failed."


def _has_enabled_ldap_user_federation(components: object) -> bool:
    if not isinstance(components, list):
        return False

    for component in components:
        if not isinstance(component, dict):
            continue
        if component.get("providerId") != "ldap":
            continue

        config = component.get("config")
        if not isinstance(config, dict):
            return True

        enabled = config.get("enabled")
        if not isinstance(enabled, list) or not enabled:
            return True

        if str(enabled[0]).lower() != "false":
            return True

    return False


async def get_keycloak_admin_access_token() -> str:
    async with httpx.AsyncClient() as client:
        token_url = (
            f"{settings.keycloak_url}/realms/{settings.keycloak_realm}"
            "/protocol/openid-connect/token"
        )
        try:
            response = await client.post(
                token_url,
                data={
                    "grant_type": "client_credentials",
                    "client_id": settings.keycloak_client_id,
                    "client_secret": settings.keycloak_client_secret,
                },
                timeout=5.0,
            )
        except (ConnectError, TimeoutException) as exc:
            logger.error("Keycloak unavailable during admin token request: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication service unavailable. Please try again later.",
            )

        if response.status_code >= 400:
            logger.error(
                "Keycloak admin token request failed with status %s: %s",
                response.status_code,
                response.text,
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to authenticate with Keycloak admin API.",
            )

        access_token = response.json().get("access_token")
        if not isinstance(access_token, str) or not access_token:
            logger.error("Keycloak admin token response did not include access_token")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Invalid Keycloak admin token response.",
            )
        return access_token


async def unlink_keycloak_identity(
    keycloak_user_id: str, provider: str, access_token: str
) -> bool:
    async with httpx.AsyncClient() as client:
        unlink_url = (
            f"{settings.keycloak_url}/admin/realms/{settings.keycloak_realm}"
            f"/users/{quote(keycloak_user_id, safe='')}"
            f"/federated-identity/{quote(provider, safe='')}"
        )

        try:
            response = await client.delete(
                unlink_url,
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=5.0,
            )
        except (ConnectError, TimeoutException) as exc:
            logger.error("Keycloak unavailable during identity unlink: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication service unavailable. Please try again later.",
            )

    if response.status_code == status.HTTP_204_NO_CONTENT:
        return True

    if response.status_code == status.HTTP_404_NOT_FOUND:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Linked identity not found.",
        )

    if response.status_code == status.HTTP_403_FORBIDDEN:
        logger.error("Keycloak denied federated identity unlink: %s", response.text)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Keycloak admin API denied the unlink request.",
        )

    if 400 <= response.status_code < 500:
        raise HTTPException(
            status_code=response.status_code,
            detail=_keycloak_error_detail(response),
        )

    return False


async def get_keycloak_idp_instances(access_token: str) -> list[dict[str, Any]]:
    async with httpx.AsyncClient() as client:
        idp_url = (
            f"{settings.keycloak_url}/admin/realms/{settings.keycloak_realm}"
            "/identity-provider/instances"
        )
        idp_response = await client.get(
            idp_url,
            headers={"Authorization": f"Bearer {access_token}"},
        )

        return idp_response.json()


async def get_keycloak_user(keycloak_user_id: str, access_token: str) -> dict[str, Any]:
    async with httpx.AsyncClient() as client:
        user_url = (
            f"{settings.keycloak_url}/admin/realms/{settings.keycloak_realm}"
            f"/users/{quote(keycloak_user_id, safe='')}"
        )
        try:
            response = await client.get(
                user_url,
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=5.0,
            )
        except (ConnectError, TimeoutException) as exc:
            logger.error("Keycloak unavailable during user lookup: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication service unavailable. Please try again later.",
            )

    if response.status_code == status.HTTP_404_NOT_FOUND:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Keycloak user not found.",
        )
    if response.status_code >= 400:
        logger.error("Keycloak user lookup failed with status %s", response.status_code)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to retrieve Keycloak user.",
        )

    try:
        user = response.json()
    except ValueError:
        user = None
    if not isinstance(user, dict):
        logger.error("Keycloak user response was not a JSON object")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Invalid Keycloak user response.",
        )
    return user


async def find_keycloak_user_by_username(
    username: str, access_token: str
) -> dict[str, Any] | None:
    async with httpx.AsyncClient() as client:
        response = await client.get(
            f"{settings.keycloak_url}/admin/realms/{settings.keycloak_realm}/users",
            params={"username": username, "exact": "true"},
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=5.0,
        )
    if response.status_code == 404:
        return None
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail="Keycloak user lookup failed.")
    users = response.json()
    return users[0] if isinstance(users, list) and users else None


async def _keycloak_admin_request(
    method: str, path: str, access_token: str, **kwargs: Any
) -> httpx.Response:
    async with httpx.AsyncClient() as client:
        response = await client.request(
            method,
            f"{settings.keycloak_url}/admin/realms/{settings.keycloak_realm}{path}",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=5.0,
            **kwargs,
        )
    if response.status_code >= 400:
        raise HTTPException(
            status_code=response.status_code, detail="Keycloak admin request failed."
        )
    return response


async def list_keycloak_federated_identities(
    user_id: str, access_token: str
) -> list[dict[str, Any]]:
    response = await _keycloak_admin_request(
        "GET", f"/users/{quote(user_id, safe='')}/federated-identity", access_token
    )
    result = response.json()
    return result if isinstance(result, list) else []


async def delete_keycloak_federated_identity(
    user_id: str, alias: str, access_token: str
) -> None:
    await _keycloak_admin_request(
        "DELETE",
        f"/users/{quote(user_id, safe='')}/federated-identity/{quote(alias, safe='')}",
        access_token,
    )


async def add_keycloak_federated_identity(
    user_id: str, identity: dict[str, Any], access_token: str
) -> None:
    await _keycloak_admin_request(
        "POST",
        f"/users/{quote(user_id, safe='')}/federated-identity/{quote(str(identity['identityProvider']), safe='')}",
        access_token,
        json={key: identity[key] for key in ("identityProvider", "userId", "userName")},
    )


async def delete_keycloak_user(user_id: str, access_token: str) -> None:
    await _keycloak_admin_request(
        "DELETE", f"/users/{quote(user_id, safe='')}", access_token
    )


async def get_linked_providers_for_user(
    keycloak_user_id: str, access_token: str
) -> list[dict[str, Any]]:
    """
    Retrieve the linked identity providers for a Keycloak user.

    This function fetches the list of identity providers linked to a specific
    Keycloak user based on the provided Keycloak user ID and access token. The response
    contains details about the linked identity providers, such as provider ID and display
    names.

    Parameters:
    keycloak_user_id: str
        The ID of the Keycloak user for which the linked identity providers should be
        retrieved.
    access_token: str
        The access token used for authenticating the request against the Keycloak admin
        API.

    Returns:
    list[dict[str, Any]]
        The linked identity-provider representations returned by Keycloak.

    Raises:
        This function does not handle exceptions, and any HTTP or network-related errors
        should be managed by the caller.
    """
    async with httpx.AsyncClient() as client:
        linked_providers_url = (
            f"{settings.keycloak_url}/admin/realms/{settings.keycloak_realm}"
            f"/users/{quote(keycloak_user_id, safe='')}"
            "/federated-identity"
        )
        linked_providers_response = await client.get(
            linked_providers_url,
            headers={"Authorization": f"Bearer {access_token}"},
        )

        return linked_providers_response.json()


async def has_keycloak_ldap_user_federation(access_token: str) -> bool:
    async with httpx.AsyncClient() as client:
        components_url = (
            f"{settings.keycloak_url}/admin/realms/{settings.keycloak_realm}/components"
        )
        components_response = await client.get(
            components_url,
            params={"type": "org.keycloak.storage.UserStorageProvider"},
            headers={"Authorization": f"Bearer {access_token}"},
        )

        return _has_enabled_ldap_user_federation(components_response.json())
