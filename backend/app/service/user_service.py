"""User management rules for the dashboard."""

from fastapi import HTTPException, status
from psycopg.errors import UniqueViolation

from app.dto.dashboard_dtos import UserCreate, UserUpdate
from app.repository import user_repository
from app.security.auth import hash_password
from app.service.audit import audit


def _conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


def create_user(data: UserCreate, current_user: dict) -> dict:
    try:
        user = user_repository.create(
            data.email.lower(), data.full_name.strip(), hash_password(data.password), data.role
        )
    except UniqueViolation:
        raise _conflict("A user with this email already exists") from None
    audit(current_user, "user.created", f"Added {user['email']} as {user['role']}",
          entity_type="user", entity_id=user["id"], after=user)
    return user


def update_user(user_id: int, data: UserUpdate, current_user: dict) -> dict:
    existing = user_repository.get_by_id(user_id)
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    loses_admin = existing["role"] == "admin" and existing["active"] and (
        data.role != "admin" or not data.active
    )
    if loses_admin and user_id == current_user["id"]:
        raise _conflict("You can't remove your own admin access")
    if loses_admin and user_repository.count_active_admins() <= 1:
        raise _conflict("There must always be at least one active admin")
    new_hash = hash_password(data.password) if data.password else None
    user = user_repository.update(user_id, data.full_name.strip(), data.role, data.active, new_hash)
    audit(current_user, "user.updated", f"Updated {existing['email']}", entity_type="user",
          entity_id=user_id, before=existing, after=user,
          details={"password_changed": True} if new_hash else None)
    return user


def delete_user(user_id: int, current_user: dict) -> None:
    if user_id == current_user["id"]:
        raise _conflict("You can't delete your own account")
    existing = user_repository.get_by_id(user_id)
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if existing["role"] == "admin" and existing["active"] and user_repository.count_active_admins() <= 1:
        raise _conflict("There must always be at least one active admin")
    user_repository.delete(user_id)
    audit(current_user, "user.deleted", f"Deleted {existing['email']}", entity_type="user",
          entity_id=user_id, before=existing)
