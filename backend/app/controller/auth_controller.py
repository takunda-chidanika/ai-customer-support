from fastapi import APIRouter, Depends, HTTPException, status

from app.dto.dashboard_dtos import LoginRequest, TokenResponse, UserOut
from app.service.audit import audit
from app.security.auth import authenticate, create_token, get_current_user

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
def login(request: LoginRequest) -> TokenResponse:
    user = authenticate(request.email, request.password)
    if user is None:
        # The email tried is kept (to spot guessing); the password never is.
        audit(None, "auth.login_failed", f"Failed login for {request.email}",
              entity_type="user", details={"email": request.email.lower()})
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Wrong email or password")
    audit(user, "auth.login", "Logged in", entity_type="user", entity_id=user["id"])
    return TokenResponse(token=create_token(user), user=UserOut(**user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(user: dict = Depends(get_current_user)) -> None:
    """Tokens are stateless; this only records the logout."""
    audit(user, "auth.logout", "Logged out", entity_type="user", entity_id=user["id"])


@router.get("/me")
def me(user: dict = Depends(get_current_user)) -> UserOut:
    return UserOut(**user)
