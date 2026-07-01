from datetime import datetime
from typing import Optional

from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy import String, Text, DateTime, Boolean


class Base(DeclarativeBase):
    pass


class Session(Base):
    """
    Server side user session to be stored in db
    """

    __tablename__ = "sessions"

    session_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    perseus_person_oid: Mapped[Optional[str]] = mapped_column(
        String(256), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    last_accessed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    valid: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    id_token: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    keycloak_user_id: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
