import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password, verify_password
from app.db.session import get_db
from app.models.user import Team, User
from app.schemas.auth import (
    RoleUpdateRequest,
    TeamCreateRequest,
    TeamResponse,
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)
from app.services.ops.audit import write_audit_log

router = APIRouter(tags=["auth"])


@router.post(
    "/auth/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_user(
    payload: UserRegisterRequest,
    db: Session = Depends(get_db),
) -> UserResponse:
    """Register a new user account."""
    settings = get_settings()
    existing = db.scalar(select(User).where(User.email == payload.email.lower()))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )

    assigned_role = payload.role if settings.ALLOW_ROLE_SELF_ASSIGN else "agent"

    user = User(
        name=payload.name or "User",
        email=payload.email.lower(),
        hashed_password=hash_password(payload.password),
        role=assigned_role,
        team_id=payload.team_id,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return UserResponse.model_validate(user)


@router.post("/auth/login", response_model=TokenResponse)
def login_user(
    payload: UserLoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Authenticate user credentials and issue a JWT access token."""
    client_ip = request.client.host if request.client else None
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None or not verify_password(payload.password, user.hashed_password):
        write_audit_log(
            db=db,
            action="auth.login_failed",
            resource_type="user",
            actor_email=payload.email.lower(),
            status="failure",
            ip_address=client_ip,
            metadata={"reason": "invalid_credentials"},
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not user.is_active:
        write_audit_log(
            db=db,
            action="auth.login_failed",
            resource_type="user",
            resource_id=str(user.id),
            actor=user,
            status="denied",
            ip_address=client_ip,
            metadata={"reason": "inactive_account"},
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )

    token = create_access_token(subject=str(user.id), role=user.role)
    write_audit_log(
        db=db,
        action="auth.login_success",
        resource_type="user",
        resource_id=str(user.id),
        actor=user,
        status="success",
        ip_address=client_ip,
        commit=True,
    )
    return TokenResponse(
        access_token=token,
        user=UserResponse.model_validate(user),
    )


@router.get("/auth/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    """Return the authenticated user's profile."""
    return UserResponse.model_validate(current_user)


@router.get("/auth/users", response_model=list[UserResponse])
def list_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("manager", "admin")),
) -> list[UserResponse]:
    """List users (restricted to managers and admins)."""
    users = db.scalars(select(User).order_by(User.created_at.desc())).all()
    return [UserResponse.model_validate(u) for u in users]


@router.patch("/auth/users/{user_id}/role", response_model=UserResponse)
def update_user_role(
    user_id: uuid.UUID,
    payload: RoleUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> UserResponse:
    """Update a user's role, team, or active state (admin only)."""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )
    prev_role = user.role
    user.role = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.team_id is not None:
        user.team_id = payload.team_id
    write_audit_log(
        db=db,
        action="auth.role_updated",
        resource_type="user",
        resource_id=str(user.id),
        actor=admin_user,
        ip_address=request.client.host if request.client else None,
        metadata={"previous_role": prev_role, "new_role": user.role},
    )
    db.commit()
    db.refresh(user)
    return UserResponse.model_validate(user)


@router.get("/teams", response_model=list[TeamResponse])
def list_teams(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("manager", "admin")),
) -> list[TeamResponse]:
    teams = db.scalars(select(Team).order_by(Team.name.asc())).all()
    return [TeamResponse.model_validate(t) for t in teams]


@router.post("/teams", response_model=TeamResponse, status_code=status.HTTP_201_CREATED)
def create_team(
    payload: TeamCreateRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> TeamResponse:
    existing = db.scalar(select(Team).where(Team.name == payload.name.strip()))
    if existing is not None:
        raise HTTPException(status_code=409, detail="Team name already exists")
    team = Team(name=payload.name.strip(), manager_id=payload.manager_id)
    db.add(team)
    db.commit()
    db.refresh(team)
    return TeamResponse.model_validate(team)
