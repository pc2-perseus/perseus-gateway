import logging
from typing import Optional

from app.core.settings import settings
from app.perseus.perseus_api import (
    get_person_by_sub,
    get_person_by_email,
    add_identity_to_person,
    create_person_from_keycloak,
    update_person_attributes,
    get_person_by_username,
)

logger = logging.getLogger(__name__)


async def provision_perseus_user(
    sub: str,
    first_name: str,
    last_name: str,
    email: str,
    username: str | None = None,
    idp_name: str | None = None,
) -> Optional[str]:
    """
    Provision a Perseus user by searching for an existing user or creating a new one.

    This function attempts to locate a person in PERSEUS using their external identity (sub).
    If found, it updates their attributes and returns `True`. If not found, it attempts to locate
    the person using their email. If located via email, it adds the external identity and
    updates the attributes. If neither search succeeds, it creates a new person in the system
    with the provided attributes.

    Args:
        sub (str): External identifier used to locate or associate the person.
        first_name (str): First name of the person.
        last_name (str): Last name of the person.
        email (str): Email address of the person.
        username (str | None): Username from the configured username-safe identity provider.
        idp_name (str | None): Optional name of the identity provider used to authenticate the user.

    Returns:
        str: Returns the OID of the newly created or existing person in PERSEUS if successful, otherwise None.
    """
    is_username_safe_login = (
        idp_name is not None
        and idp_name.casefold() == settings.username_safe_idp.casefold()
    )
    safe_username = username if is_username_safe_login and username else None

    # GET /service/PersonSearch/search?external_id={sub} → person found → update attributes via PersonEdit
    person = await _find_person_by_sub(sub)
    if person:
        logger.debug("Found person with sub in PERSEUS: %s", person["_id"])
        return await _update_attributes_and_get_oid(
            person, first_name, last_name, email, safe_username
        )

    # Not found → if it's a user from the username safe idp, GET /service/PersonSearch/search?search={username}
    # → person found → add identity via POST /service/PersonIdentity/link
    if safe_username:
        logger.debug(
            "Person with sub not found in PERSEUS, but it is a user from the username safe idp. Searching by username instead: %s",
            safe_username,
        )
        person = await _find_person_by_username(safe_username)
        if person:
            logger.debug("Found person with username in PERSEUS: %s", person["_id"])
            await _add_identity(person["_id"], "keycloak", sub)
            return person["_id"]

    # Not found → GET /service/PersonSearch/search?search={email} → person found → add identity via POST /service/PersonIdentity/link + update attributes via PersonEdit
    logger.debug(
        "Person with sub not found in PERSEUS, searching by email instead: %s",
        email,
    )
    person = await _find_person_by_email(email)
    if person:
        logger.debug("Found person with email in PERSEUS: %s", person["_id"])
        await _add_identity(person["_id"], "keycloak", sub)
        return await _update_attributes_and_get_oid(
            person, first_name, last_name, email, safe_username
        )

    # Not found → create a new person via POST /service/PersonCreate/create with identities: [{ external_id: sub, provider: idp_alias }]
    logger.debug(
        "Person with sub and email not found in PERSEUS, creating new person: %s",
        email,
    )
    person_oid = await _create_person(
        sub, email, first_name, last_name, username=safe_username
    )
    if person_oid:
        logger.debug("Created new person in PERSEUS: %s", person_oid)
        return person_oid

    logger.warning(
        "Failed to create new person in PERSEUS while provisioning user with sub '%s' and email: '%s'",
        sub,
        email,
    )
    return None


async def _update_attributes_and_get_oid(
    person: dict,
    first_name: str,
    last_name: str,
    email: str,
    username: str | None = None,
) -> str:
    result = await _update_person_attributes(
        person["_id"], person, first_name, last_name, email, username=username
    )
    if not result:
        logger.error(
            "Failed to update attributes for person '%s' in PERSEUS", person["_id"]
        )
    return person["_id"]


async def _update_person_attributes(
    person_oid: str,
    current_person: dict,
    firstname: str,
    lastname: str,
    email: str,
    username: str | None = None,
) -> bool:
    """
    Updates the attributes of a person with data from IdP.

    Args:
        person_oid: The oid for the person.
        current_person: A dictionary containing the current details of the person.
        firstname: The first name of the person coming from IdP.
        lastname: The last name of the person coming from IdP.
        email: The email address of the person coming from IdP.
        username: The username of the person coming from IdP, if applicable.

    Returns:
        A boolean indicating whether the update operation was successful or not.
    """
    # Copy the current person
    updated_person = current_person.copy()
    # Omit username unless a username-safe login explicitly supplied one.
    updated_person.pop("username", None)

    updated_person["firstname"] = firstname
    updated_person["lastname"] = lastname
    updated_person["email"] = email

    if username is not None:
        updated_person["username"] = username
    return await update_person_attributes(person_oid, updated_person)


async def _find_person_by_sub(sub: str) -> Optional[dict]:
    return await get_person_by_sub(sub=sub)


async def _find_person_by_email(email: str) -> Optional[dict]:
    return await get_person_by_email(email)


async def _find_person_by_username(username: str) -> Optional[dict]:
    return await get_person_by_username(username)


async def _add_identity(person_oid: str, provider: str, external_id: str) -> bool:
    return await add_identity_to_person(person_oid, provider, external_id)


async def _create_person(
    sub: str, email: str, first_name: str, last_name: str, username: str | None = None
) -> Optional[str]:
    return await create_person_from_keycloak(
        sub, first_name, last_name, email, username=username
    )
