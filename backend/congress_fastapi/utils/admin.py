from datetime import datetime, timezone
from typing import Optional

from fastapi import Header, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session as OrmSession

from congress_db.models import Session as UserSession
from congress_db.models import User, UserBlock
from congress_db.session import engine


def get_session_user(token: str) -> Optional[User]:
    """The user of a session on the new site, unless it ended or the user is blocked"""
    with OrmSession(engine, expire_on_commit=False) as session:
        return (
            session.query(User)
            .join(UserSession, UserSession.user_id == User.id)
            .outerjoin(UserBlock, UserBlock.email == func.lower(User.email))
            .filter(
                UserSession.session_token == token,
                UserSession.expires > datetime.now(timezone.utc),
                UserBlock.email.is_(None),
            )
            .first()
        )


def require_admin(authorization: Optional[str] = Header(None)) -> User:
    """
    Only lets admins through. Takes the session token of the new site as a bearer token,
    and reads the role from the database for each request.
    """
    scheme, _, token = (authorization or "").partition(" ")
    user = get_session_user(token) if scheme.lower() == "bearer" and token else None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Not signed in")
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Admins only")
    return user
