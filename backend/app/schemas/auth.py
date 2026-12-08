from pydantic import BaseModel, Field

from app.schemas.common import PhoneNumber
from app.schemas.user import UserRead


class LoginRequest(BaseModel):
    phone_number: PhoneNumber
    password: str = Field(min_length=1, examples=["Freight@2026"])


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="Lifetime in seconds.")
    user: UserRead
