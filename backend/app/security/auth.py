"""Dashboard authentication: password hashing, login tokens, and role checks."""

from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash

from app.config.settings import settings
from app.repository import user_repository

password_hash = PasswordHash.recommended()  # argon2
bearer = HTTPBearer(auto_error=False)
ALGORITHM = "HS256"

# Verified against when the email is unknown, so a wrong email takes as long as a wrong password.
_DUMMY_HASH = password_hash.hash("not-a-real-password")


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def authenticate(email: str, password: str) -> dict | None:
    """Return the user (without its hash) for a correct, active login, else None."""
    user = user_repository.get_by_email(email)
    if user is None:
        password_hash.verify(password, _DUMMY_HASH)
        return None
    if not password_hash.verify(password, user["password_hash"]) or not user["active"]:
        return None
    return {key: value for key, value in user.items() if key != "password_hash"}


def create_token(user: dict) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user["id"]),
        "role": user["role"],
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_expiry_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def get_current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    """The logged-in user. Read fresh from the database, so a disabled user is out at once."""
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not logged in",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    try:
        payload = jwt.decode(credentials.credentials, settings.jwt_secret, algorithms=[ALGORITHM])
        user = user_repository.get_by_id(int(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise unauthorized from None
    if user is None or not user["active"]:
        raise unauthorized
    user_repository.touch_last_seen(user["id"])  # presence for auto-assignment
    return user


def require_role(*roles: str):
    """Dependency that lets only users with one of these roles through."""

    def check(user: dict = Depends(get_current_user)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not allowed")
        return user

    return check
