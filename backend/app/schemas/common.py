import re
from typing import Annotated, Generic, TypeVar

from pydantic import AfterValidator, BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int = Field(description="Total rows matching the filters (ignoring limit/offset).")
    limit: int
    offset: int


class Message(BaseModel):
    detail: str


_PHONE_RE = re.compile(r"^\+?[1-9]\d{6,14}$")


def _normalize_phone(value: str) -> str:
    cleaned = re.sub(r"[\s\-()]", "", value)
    if not _PHONE_RE.match(cleaned):
        raise ValueError("phone number must be in international format, e.g. +9779812345678 or +8613812345678")
    return cleaned if cleaned.startswith("+") else f"+{cleaned}"


PhoneNumber = Annotated[str, Field(examples=["+9779800000001"]), AfterValidator(_normalize_phone)]
