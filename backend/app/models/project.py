from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class Project(TimestampMixin, Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    series_name: Mapped[str | None] = mapped_column(String(255), nullable=True)

    episodes: Mapped[list["Episode"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    thumbnail_templates: Mapped[list["ThumbnailTemplate"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
