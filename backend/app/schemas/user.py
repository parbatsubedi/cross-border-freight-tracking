import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import Language, UserRole
from app.schemas.common import ORMModel, PhoneNumber


class UserBase(BaseModel):
    full_name: str = Field(min_length=2, max_length=150, examples=["Sita Shrestha"])
    phone_number: PhoneNumber
    role: UserRole
    preferred_lang: Language = Language.EN
    company_id: uuid.UUID | None = None


class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=128, examples=["Freight@2026"])


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    preferred_lang: Language | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)


class UserRead(ORMModel):
    user_id: uuid.UUID
    full_name: str
    phone_number: str
    role: UserRole
    preferred_lang: Language
    company_id: uuid.UUID | None
    created_at: datetime
