from sqlalchemy import ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class ThumbnailTemplate(TimestampMixin, Base):
    __tablename__ = "thumbnail_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False)
    style_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    layout_description: Mapped[str] = mapped_column(Text, nullable=False)

    project: Mapped["Project"] = relationship(back_populates="thumbnail_templates")
