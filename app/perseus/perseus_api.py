import logging
from typing import Optional

from app.perseus import perseus_client

logger = logging.getLogger(__name__)


async def get_person_by_sub(sub: str) -> Optional[dict]:
    search_resp = await perseus_client.call_perseus_api(
        path="service/PersonSearch/search",
        method="GET",
        data={"external_id": sub},
    )

    if search_resp.status_code != 200:
        logger.warning(
            "PERSEUS Person Search failed for sub '%s' with status %d",
            sub,
            search_resp.status_code,
        )
        return None

    data = search_resp.data

    if data["persons"] is None or len(data["persons"]) == 0:
        return None

    return data["persons"][0]


async def get_person_by_oid(person_oid: str) -> Optional[dict]:
    response = await perseus_client.call_perseus_api(
        path=f"service/PersonSearch/{person_oid}", method="GET"
    )
    if response.status_code != 200 or not isinstance(response.data, dict):
        logger.warning("PERSEUS Person Search failed for OID '%s'", person_oid)
        return None
    person = response.data.get("person")
    return person if isinstance(person, dict) else None


async def replace_person_identity(
    person_oid: str, old_external_id: str, new_external_id: str
) -> bool:
    response = await perseus_client.call_perseus_api(
        path="service/PersonIdentity/replace",
        method="POST",
        data={
            "person_id": person_oid,
            "provider": "keycloak",
            "old_external_id": old_external_id,
            "new_external_id": new_external_id,
        },
    )
    if response.status_code != 200:
        logger.error("PERSEUS identity replacement failed for person '%s'", person_oid)
        return False
    return True


async def _search_person_by_field(field: str, value: str) -> Optional[dict]:
    search_resp = await perseus_client.call_perseus_api(
        path="service/PersonSearch/search",
        method="GET",
        data={"search": value},
    )

    if search_resp.status_code != 200:
        logger.warning(
            "PERSEUS Person Search failed for '%s' with status %d",
            value,
            search_resp.status_code,
        )
        return None

    for item in search_resp.data["persons"] or []:
        item_value = item.get(field)

        if item_value is None:
            continue

        if item_value.lower() == value.lower():
            return item

    return None


async def get_person_by_email(email: str) -> Optional[dict]:
    return await _search_person_by_field("email", email)


async def get_person_by_username(username: str) -> Optional[dict]:
    return await _search_person_by_field("username", username)


async def create_person_from_keycloak(
    sub: str,
    firstname: str,
    lastname: str,
    email: str,
    username: str | None = None,
) -> Optional[str]:
    """
    Creates a new person in PERSEUS using the Keycloak user information.

    This function utilizes the Keycloak user details to create a corresponding
    person record in PERSEUS. The user information includes a unique
    identifier (`sub`), username, first name, last name, and optionally an email
    address. If the person creation process is successful, the function returns
    the OID (Object Identifier) of the newly created record. If the process
    fails, it logs the failure and returns None.

    Parameters:
        sub (str): A unique identifier from Keycloak for the user.
        firstname (str): The first name of the user.
        lastname (str): The last name of the user.
        email (str): The email address of the user.
        username (str | None): The username of the user, optional.

    Returns:
        Optional[str]: The OID of the newly created person in the PERSEUS system
        if the creation is successful. Otherwise, returns None.
    """
    payload = {
        "email": email,
        "firstname": firstname,
        "lastname": lastname,
        "identities": [{"external_id": sub, "provider": "keycloak"}],
    }

    if username:
        payload["username"] = username

    create_resp = await perseus_client.call_perseus_api(
        path="service/PersonCreate/create",
        method="POST",
        data=payload,
    )

    if create_resp.status_code != 200:
        logger.warning(
            "PERSEUS Person Create failed for '%s' with status %d",
            email,
            create_resp.status_code,
        )
        return None

    if create_resp.data and create_resp.data.get("oid"):
        logger.info(
            "Created new PERSEUS Person for email '%s' with OID '%s'",
            email,
            create_resp.data.get("oid"),
        )
        return create_resp.data.get("oid")

    return None


async def add_identity_to_person(
    person_oid: str, provider: str, external_id: str
) -> bool:
    link_resp = await perseus_client.call_perseus_api(
        path="service/PersonIdentity/link",
        method="POST",
        data={
            "person_id": person_oid,
            "external_id": external_id,
            "provider": provider,
        },
    )

    if link_resp.status_code != 200:
        if link_resp.status_code == 409:
            logger.warning(
                "Identity already linked to another person. It was tried to link it to person '%s'",
                person_oid,
            )
        else:
            logger.warning(
                "PERSEUS Person Identity Link failed for person '%s' with status %d",
                person_oid,
                link_resp.status_code,
            )
        return False
    return True


async def update_person_attributes(person_oid: str, person: dict) -> bool:
    person["_id"] = person_oid

    update_resp = await perseus_client.call_perseus_api(
        path=f"service/PersonEdit/{person_oid}",
        method="POST",
        data=person,
    )

    if update_resp.status_code != 200:
        logger.warning(
            "PERSEUS Person Update failed for person '%s' with status %d",
            person_oid,
            update_resp.status_code,
        )
        return False
    return True
