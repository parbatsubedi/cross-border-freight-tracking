import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import CompanyType
from app.schemas.common import ORMModel


class CompanyBase(BaseModel):
    name: str = Field(min_length=2, max_length=200, examples=["Kathmandu Demo Traders Pvt. Ltd."])
    pan_vat_no: str = Field(pattern=r"^\d{9}$", description="9-digit Nepal PAN/VAT number.", examples=["600000001"])
    company_type: CompanyType


class CompanyCreate(CompanyBase):
    pass


class CompanyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    company_type: CompanyType | None = None


class CompanyRead(ORMModel, CompanyBase):
    company_id: uuid.UUID
    created_at: datetime
