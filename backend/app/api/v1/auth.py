"""
Invite-Only Authentication Router (`/api/v1/industrial/auth`).
Zero public /signup endpoint. Onboarding strictly via admin/yard invites + Gmail SMTP.
"""

from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ...services.auth_service import AuthUser, get_auth_service, get_current_user, require_roles

router = APIRouter(prefix="/api/v1/industrial/auth", tags=["Authentication & Invites"])


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3)
    password: str = Field(..., min_length=1)


class CreateInviteRequest(BaseModel):
    email: str = Field(..., min_length=5)
    full_name: str = Field(..., min_length=2)
    role: str
    tenant_id: Optional[str] = None
    insurer_org_id: Optional[str] = None
    insurer_org_name: Optional[str] = None


class AcceptInviteRequest(BaseModel):
    token: str = Field(..., min_length=8)
    password: str = Field(..., min_length=8)
    full_name: Optional[str] = None


class ForgotPasswordRequest(BaseModel):
    email: str = Field(..., min_length=5)


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=8)
    new_password: str = Field(..., min_length=8)


@router.post("/login")
def login(payload: LoginRequest):
    return get_auth_service().authenticate(payload.email, payload.password)


@router.get("/me")
def get_me(user: AuthUser = Depends(get_current_user)):
    return user.model_dump()


@router.get("/invites")
def list_invites(user: AuthUser = Depends(require_roles("admin", "yard"))):
    return {"items": get_auth_service().list_invites(user)}


@router.post("/invites")
def create_invite(
    payload: CreateInviteRequest,
    user: AuthUser = Depends(require_roles("admin", "yard")),
):
    return get_auth_service().create_invite(
        actor=user,
        email=payload.email,
        full_name=payload.full_name,
        role=payload.role,
        tenant_id=payload.tenant_id,
        insurer_org_id=payload.insurer_org_id,
        insurer_org_name=payload.insurer_org_name,
    )


@router.get("/invites/{token}")
def preview_invite(token: str):
    return get_auth_service().preview_invite(token)


@router.post("/accept-invite")
def accept_invite(payload: AcceptInviteRequest):
    return get_auth_service().accept_invite(
        raw_token=payload.token,
        password=payload.password,
        full_name=payload.full_name,
    )


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest):
    return get_auth_service().request_password_reset(payload.email)


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest):
    return get_auth_service().confirm_password_reset(payload.token, payload.new_password)
