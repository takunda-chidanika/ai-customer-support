"""User management. Admins only."""

from fastapi import APIRouter, Depends, Response, status

from app.dto.dashboard_dtos import UserCreate, UserOut, UserUpdate
from app.repository import user_repository
from app.security.auth import require_role
from app.service import user_service

router = APIRouter(prefix="/api/users", tags=["users"])
admin_only = require_role("admin")


@router.get("", dependencies=[Depends(admin_only)])
def list_users() -> list[UserOut]:
    return [UserOut(**user) for user in user_repository.list_users()]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_user(data: UserCreate, current: dict = Depends(admin_only)) -> UserOut:
    return UserOut(**user_service.create_user(data, current))


@router.put("/{user_id}")
def update_user(user_id: int, data: UserUpdate, current: dict = Depends(admin_only)) -> UserOut:
    return UserOut(**user_service.update_user(user_id, data, current))


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(user_id: int, current: dict = Depends(admin_only)) -> Response:
    user_service.delete_user(user_id, current)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
