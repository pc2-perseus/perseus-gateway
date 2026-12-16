import logging
from typing import Any

from fastapi import HTTPException
from httpx import ConnectError, TimeoutException

from app.auth.keycloak import (
    add_keycloak_federated_identity,
    delete_keycloak_federated_identity,
    delete_keycloak_user,
    find_keycloak_user_by_username,
    get_keycloak_admin_access_token,
    get_keycloak_user,
    list_keycloak_federated_identities,
)
from app.perseus.perseus_api import (
    get_person_by_oid,
    get_person_by_sub,
    replace_person_identity,
)

logger = logging.getLogger(__name__)


async def consolidate_if_needed(sub: str, person_oid: str) -> bool:
    """Move a brokered user's IdP links onto the LDAP user when assigned by PERSEUS."""
    try:
        token = await get_keycloak_admin_access_token()
        brokered = await get_keycloak_user(sub, token)
        if brokered.get("federationLink"):
            return False
        person = await get_person_by_oid(person_oid)
        username = person.get("username") if person else None
        if not isinstance(username, str) or not username:
            return False
        ldap_user = await find_keycloak_user_by_username(username, token)
        if not ldap_user:
            logger.info(
                "No LDAP Keycloak user found for PERSEUS person '%s'", person_oid
            )
            return False
        if ldap_user.get("username") != username:
            logger.warning(
                "Cannot consolidate person '%s': LDAP username does not exactly match the PERSEUS username",
                person_oid,
            )
            return False
        if not ldap_user.get("id"):
            logger.warning(
                "LDAP user for PERSEUS person '%s' has no stored Keycloak ID; ensure LDAP Import Users is enabled",
                person_oid,
            )
            return False
        if not ldap_user.get("federationLink"):
            logger.info(
                "Keycloak user matching PERSEUS person '%s' is not LDAP-backed",
                person_oid,
            )
            return False
        ldap_id = str(ldap_user["id"])

        identities = await list_keycloak_federated_identities(sub, token)
        if not identities:
            logger.info(
                "No federated identities remain on brokered Keycloak user '%s'; another login may have consolidated it",
                sub,
            )
            return False
        target_identities = await list_keycloak_federated_identities(ldap_id, token)
        aliases = {identity.get("identityProvider") for identity in target_identities}
        conflict = next(
            (
                identity
                for identity in identities
                if identity.get("identityProvider") in aliases
            ),
            None,
        )
        if conflict:
            logger.warning(
                "Cannot consolidate person '%s': LDAP user already has provider '%s'",
                person_oid,
                conflict.get("identityProvider"),
            )
            return False

        brokered_person = await get_person_by_sub(sub)
        if brokered_person and brokered_person.get("_id") == person_oid:
            replace_identity = True
        else:
            ldap_person = await get_person_by_sub(ldap_id)
            if ldap_person and ldap_person.get("_id") == person_oid:
                replace_identity = False
            else:
                logger.warning(
                    "Cannot consolidate person '%s': PERSEUS keycloak identity does not match either Keycloak user",
                    person_oid,
                )
                return False

        moved: list[dict[str, Any]] = []
        try:
            for identity in identities:
                await delete_keycloak_federated_identity(
                    sub, identity["identityProvider"], token
                )
                moved.append(identity)
                await add_keycloak_federated_identity(ldap_id, identity, token)

            if replace_identity:
                if not await replace_person_identity(person_oid, sub, ldap_id):
                    raise RuntimeError("PERSEUS identity replacement failed")
        except (ConnectError, TimeoutException):
            raise
        except Exception as exc:
            if isinstance(exc, HTTPException) and exc.status_code == 403:
                logger.error(
                    "Keycloak user consolidation denied; enable manage-users for the gateway service account"
                )
            else:
                logger.exception(
                    "Keycloak user consolidation failed for person '%s'", person_oid
                )
            for identity in reversed(moved):
                try:
                    await delete_keycloak_federated_identity(
                        ldap_id, identity["identityProvider"], token
                    )
                except (ConnectError, TimeoutException):
                    raise
                except Exception:
                    logger.warning(
                        "Provider '%s' was not present on LDAP during rollback",
                        identity.get("identityProvider"),
                    )
                try:
                    await add_keycloak_federated_identity(sub, identity, token)
                except (ConnectError, TimeoutException):
                    raise
                except Exception:
                    logger.exception(
                        "Failed to restore provider '%s' for person '%s'",
                        identity.get("identityProvider"),
                        person_oid,
                    )
            return False

        try:
            await delete_keycloak_user(sub, token)
        except (ConnectError, TimeoutException):
            raise
        except Exception:
            logger.exception(
                "Could not delete consolidated brokered Keycloak user '%s'", sub
            )

        logger.info(
            "Consolidated person '%s': Keycloak users '%s' and '%s'; moved providers %s",
            person_oid,
            sub,
            ldap_id,
            [identity.get("identityProvider") for identity in moved],
        )
        return True
    except HTTPException as exc:
        if exc.status_code == 403:
            logger.error(
                "Keycloak user consolidation denied; enable manage-users for the gateway service account"
            )
            return False
        if exc.status_code == 404:
            logger.info(
                "Keycloak user disappeared during consolidation; retry is unnecessary"
            )
            return False
        if exc.status_code != 503:
            logger.error(
                "Keycloak admin request failed during consolidation (status %s)",
                exc.status_code,
            )
            return False
        raise
