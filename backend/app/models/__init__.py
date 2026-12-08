"""ORM models. Import every model module here so Alembic autogenerate can see it."""

from app.core.database import Base

__all__ = ["Base"]
