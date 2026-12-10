from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

UserRole = Literal["agent", "manager", "admin"]


class UserRegisterRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    full_name: str | None = Field(default=None, min_length=2, max_length=255)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: UserRole = "agent"
    team_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def ensure_name(self) -> "UserRegisterRequest":
        resolved = (self.name or self.full_name or "").strip()
        if len(resolved) < 2:
            raise ValueError("name must be at least 2 characters")
        self.name = resolved
        return self


class UserLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    email: EmailStr
    role: str
    team_id: uuid.UUID | None = None
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class RoleUpdateRequest(BaseModel):
    role: UserRole
    is_active: bool | None = None
    team_id: uuid.UUID | None = None


class TeamCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    manager_id: uuid.UUID | None = None


class TeamResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    manager_id: uuid.UUID | None = None
    created_at: datetime
