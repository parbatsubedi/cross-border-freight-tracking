import uuid
from typing import TYPE_CHECKING

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import CompanyType, db_enum
from app.models.mixins import TimestampMixin, uuid_pk

if TYPE_CHECKING:
    from app.models.user import User


class Company(TimestampMixin, Base):
    __tablename__ = "companies"

    company_id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # Nepal Permanent Account Number / VAT registration (9 digits).
    pan_vat_no: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    company_type: Mapped[CompanyType] = mapped_column(db_enum(CompanyType, "company_type"), nullable=False)

    users: Mapped[list["User"]] = relationship(back_populates="company", lazy="raise")
