from sqlalchemy import Enum, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.enums import SubtitleLanguage, SubtitleSource


class SubtitleTrack(TimestampMixin, Base):
    __tablename__ = "subtitle_tracks"

    id: Mapped[int] = mapped_column(primary_key=True)
    episode_id: Mapped[int] = mapped_column(ForeignKey("episodes.id"), nullable=False)
    language: Mapped[SubtitleLanguage] = mapped_column(Enum(SubtitleLanguage), nullable=False)
    source: Mapped[SubtitleSource] = mapped_column(Enum(SubtitleSource), nullable=False)
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)

    episode: Mapped["Episode"] = relationship(back_populates="subtitle_tracks")
