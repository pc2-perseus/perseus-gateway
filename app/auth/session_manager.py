from typing import Optional

from sqlalchemy.orm import Session as OrmSession
from fastapi import Request

from app.core.models import Session as DbSession
from app.core.security import now_utc, session_expiry_time, generate_session_id

SESSION_ID_SESSION_KEY = "session_id"


def create_session(
    db: OrmSession,
    perseus_oid: str,
    id_token: Optional[str] = None,
    keycloak_user_id: Optional[str] = None,
) -> DbSession:
    """
    Create a new session record in the DB and return it.
    """

    session_id = generate_session_id()
    now = now_utc()
    expires = session_expiry_time(now)

    db_session = DbSession(
        session_id=session_id,
        perseus_person_oid=perseus_oid,
        created_at=now,
        last_accessed_at=now,
        expires_at=expires,
        valid=True,
        id_token=id_token,
        keycloak_user_id=keycloak_user_id,
    )
    db.add(db_session)
    db.commit()
    db.refresh(db_session)
    return db_session


def validate_session(db: OrmSession, session_id: str) -> Optional[DbSession]:
    """
    Check if the given session ID is valid and not expired.
    If valid, update last_access_at AND extend expires_at.
    Otherwise return None.
    """

    now = now_utc()
    db_session = (
        db.query(DbSession)
        .filter(
            DbSession.session_id == session_id,
            DbSession.valid,
            DbSession.expires_at > now,
        )
        .first()
    )
    if db_session:
        db_session.last_accessed_at = now
        db_session.expires_at = session_expiry_time(now)
        db.commit()
        db.refresh(db_session)
        return db_session
    return None


def invalidate_session(db: OrmSession, session_id: str) -> None:
    """
    Mark a session as invalid in the DB.
    """

    db_session = (
        db.query(DbSession)
        .filter(DbSession.session_id == session_id, DbSession.valid)
        .first()
    )
    if db_session:
        db_session.valid = False
        db.commit()


def add_perseus_oid_to_session(
    db: OrmSession, session_id: str, perseus_oid: str
) -> None:
    """
    Update the session to include the PERSEUS person OID.
    """

    db_session = (
        db.query(DbSession)
        .filter(DbSession.session_id == session_id, DbSession.valid)
        .first()
    )
    if db_session:
        db_session.perseus_person_oid = perseus_oid
        db.commit()


def get_id_token_from_session(db: OrmSession, session_id: str) -> Optional[str]:
    """
    Return the Keycloak id_token stored for the given session, or None.
    """
    db_session = db.query(DbSession).filter(DbSession.session_id == session_id).first()
    return db_session.id_token if db_session else None


def get_keycloak_user_id_from_session(db: OrmSession, session_id: str) -> Optional[str]:
    """
    Return the Keycloak user ID stored for the given session, or None.
    """
    db_session = db.query(DbSession).filter(DbSession.session_id == session_id).first()
    return db_session.keycloak_user_id if db_session else None


def get_sesssion_id_from_cookie(request: Request) -> Optional[str]:
    """
    Read the session ID from the middleware-backed session.
    """

    session_id = request.session.get(SESSION_ID_SESSION_KEY)
    return session_id if isinstance(session_id, str) and session_id else None


def clear_request_session(request: Request) -> None:
    """
    Remove application auth data from the middleware-backed session.
    """

    request.session.pop(SESSION_ID_SESSION_KEY, None)


def get_perseus_person_oid_from_session(
    request: Request, db: OrmSession
) -> Optional[str]:
    """
    Check if a valid session exists and return the authenticated PERSEUS person OID.
    """

    session_id = get_sesssion_id_from_cookie(request)
    if not session_id:
        return None

    db_session: Optional[DbSession] = validate_session(db, session_id)
    if not db_session or not db_session.perseus_person_oid:
        clear_request_session(request)
        return None

    return db_session.perseus_person_oid


# TODO: remove deprecated function and move all callers to new function
def get_username_from_session(request: Request, db: OrmSession) -> Optional[str]:
    """
    Legacy compatibility wrapper that now resolves the authenticated PERSEUS person OID.
    """

    return get_perseus_person_oid_from_session(request, db)
