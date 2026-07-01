import json
from fastapi import HTTPException

from app.auth.keycloak import (
    get_keycloak_admin_access_token,
    get_keycloak_idp_instances,
    has_keycloak_ldap_user_federation,
)
from app.core.settings import settings
from app.core.utils import resolve_config_path

config_path = resolve_config_path(settings.login_options_path)


# Define the common type for login options
LoginOptions = list[dict[str, str]]
LDAP_LOGIN_IDENTIFIER = "ldap"


async def get_login_options() -> LoginOptions:
    mode = settings.login_options.upper()

    if mode == "FILE":
        return get_login_options_from_file()

    if mode == "KEYCLOAK":
        return await get_login_options_from_keycloak()

    raise HTTPException(status_code=404)


def get_login_options_from_file() -> LoginOptions:
    try:
        with config_path.open("r", encoding="utf-8") as f:
            data = json.load(f)

        if not isinstance(data, list):
            raise ValueError()

        for item in data:
            if "identifier" not in item or "display_name" not in item:
                raise ValueError()

        return data
    except Exception:
        raise HTTPException(status_code=404)


async def get_login_options_from_keycloak() -> LoginOptions:
    access_token = await get_keycloak_admin_access_token()

    providers = await get_keycloak_idp_instances(access_token)
    login_options = [
        {
            "identifier": provider["alias"],
            "display_name": provider["displayName"]
            if provider.get("displayName")
            else provider["alias"],
        }
        for provider in providers
    ]
    if await has_keycloak_ldap_user_federation(access_token):
        login_options.append(
            {
                "identifier": LDAP_LOGIN_IDENTIFIER,
                "display_name": "LDAP",
            }
        )

    return login_options
