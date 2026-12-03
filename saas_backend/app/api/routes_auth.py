"""
saas_backend/app/api/routes_auth.py
Authentication routes: register, login (token), and current-user.
"""

from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import demo_auth_enabled, demo_auth_tenant_id, registration_enabled
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.db.database import get_db
from app.models.entities import User

router = APIRouter()

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token")


# ── Pydantic schemas ──────────────────────────────────────────────────────────
class RegisterRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    username: str
    tenant_id: str


class UserMeResponse(BaseModel):
    id: int
    username: str
    role: str
    tenant_id: str
    is_active: bool


# ── Dependency: get current user from JWT ─────────────────────────────────────
def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    payload = decode_access_token(token)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    username: Optional[str] = payload.get("sub")
    if username is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token missing subject")
    user = db.query(User).filter(User.username == username).first()
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")
    return user


# ── Routes ────────────────────────────────────────────────────────────────────
@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    """Register a viewer account when registration is explicitly enabled."""
    if not registration_enabled():
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Registration is disabled.")

    existing = db.query(User).filter(User.username == payload.username).first()
    if existing:
        raise HTTPException(status_code=400, detail="Username already registered")
    user = User(
        username=payload.username,
        hashed_password=hash_password(payload.password),
        role="viewer",
        tenant_id="default-tenant",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"message": f"User '{user.username}' created successfully", "id": user.id}


@router.post("/auth/token", response_model=TokenResponse)
def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    """Login with username + password; returns a JWT bearer token.

    Demo mode (``DEMO_AUTH``, on by default) accepts any credentials. The
    account is auto-created on first use so the rest of the API keeps a real
    tenant/user to work with. Set ``DEMO_AUTH=false`` for strict checks.
    """
    username = ((form_data.username or "").strip() or "demo@deped.gov.ph")[:120]
    password = form_data.password or ""
    user = db.query(User).filter(User.username == username).first()

    if demo_auth_enabled():
        if user is None:
            tenant_id = demo_auth_tenant_id()
            if tenant_id is None:
                seeded = db.query(User).order_by(User.id).first()
                tenant_id = seeded.tenant_id if seeded else "default-tenant"
            user = User(
                username=username,
                hashed_password=hash_password(password or "demo"),
                role="admin",
                tenant_id=tenant_id,
                is_active=True,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
        elif not user.is_active:
            user.is_active = True
            db.commit()
            db.refresh(user)
    else:
        if not user or not verify_password(password, user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect username or password",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if not user.is_active:
            raise HTTPException(status_code=400, detail="Account is disabled")

    token = create_access_token(
        data={"sub": user.username, "role": user.role, "tenant_id": user.tenant_id}
    )
    return TokenResponse(
        access_token=token,
        role=user.role,
        username=user.username,
        tenant_id=user.tenant_id,
    )


@router.get("/auth/me", response_model=UserMeResponse)
def me(current_user: User = Depends(get_current_user)):
    """Return the currently authenticated user's profile."""
    return UserMeResponse(
        id=current_user.id,
        username=current_user.username,
        role=current_user.role,
        tenant_id=current_user.tenant_id,
        is_active=current_user.is_active,
    )
