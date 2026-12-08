import uuid
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import Language, UserRole, db_enum
from app.models.mixins import TimestampMixin, uuid_pk

if TYPE_CHECKING:
    from app.models.company import Company


class User(TimestampMixin, Base):
    __tablename__ = "users"

    user_id: Mapped[uuid.UUID] = uuid_pk()
    # Nullable: hired freelance drivers are not employees of any registered company.
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("companies.company_id", ondelete="SET NULL"), index=True
    )
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    phone_number: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(db_enum(UserRole, "user_role"), nullable=False)
    preferred_lang: Mapped[Language] = mapped_column(
        db_enum(Language, "preferred_lang"), nullable=False, default=Language.EN, server_default=Language.EN.value
    )

    company: Mapped["Company | None"] = relationship(back_populates="users", lazy="raise")
