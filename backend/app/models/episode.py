from sqlalchemy import Enum, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.enums import EpisodeStatus, SourcePlatform


class Episode(TimestampMixin, Base):
    __tablename__ = "episodes"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False)
    episode_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    source_platform: Mapped[SourcePlatform] = mapped_column(Enum(SourcePlatform), nullable=False)
    status: Mapped[EpisodeStatus] = mapped_column(
        Enum(EpisodeStatus), nullable=False, default=EpisodeStatus.PENDING
    )

    project: Mapped["Project"] = relationship(back_populates="episodes")
    jobs: Mapped[list["Job"]] = relationship(back_populates="episode", cascade="all, delete-orphan")
    subtitle_tracks: Mapped[list["SubtitleTrack"]] = relationship(
        back_populates="episode", cascade="all, delete-orphan"
    )
    asset_files: Mapped[list["AssetFile"]] = relationship(back_populates="episode", cascade="all, delete-orphan")
    blur_regions: Mapped[list["BlurRegion"]] = relationship(back_populates="episode", cascade="all, delete-orphan")
