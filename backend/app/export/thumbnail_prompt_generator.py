import json
from pathlib import Path

from sqlalchemy.orm import Session

from app.models.enums import SubtitleLanguage
from app.models.episode import Episode
from app.models.project import Project
from app.models.subtitle_track import SubtitleTrack
from app.models.thumbnail_template import ThumbnailTemplate


def _get_video_content_summary(episode_id: int, model: str, client, db: Session) -> str:
    """Extract a short content summary from Vietnamese subtitles for thumbnail relevance."""
    vi_track = (
        db.query(SubtitleTrack)
        .filter(SubtitleTrack.episode_id == episode_id, SubtitleTrack.language == SubtitleLanguage.VI)
        .order_by(SubtitleTrack.id.desc())
        .first()
    )
    if vi_track is None or not Path(vi_track.file_path).exists():
        return ""

    srt_text = Path(vi_track.file_path).read_text(encoding="utf-8")[:3000]
    if not srt_text.strip():
        return ""

    response = client.chat.completions.create(
        model=model,
        messages=[
            {
                "role": "system",
                "content": (
                    "Dựa vào nội dung phụ đề bên dưới, mô tả NGẮN GỌN (1-2 câu) chủ đề/bối cảnh của video. "
                    "Ví dụ: 'gameplay Minecraft xây nhà dưới nước', 'phim ngắn kinh dị về căn nhà hoang'. "
                    "Trả lời CHỈ bằng mô tả, không giải thích thêm."
                ),
            },
            {"role": "user", "content": srt_text},
        ],
    )
    return response.choices[0].message.content.strip()


def get_or_create_thumbnail_prompt(
    episode_id: int, genre: str, series_context: str | None, model: str, client, db: Session
) -> str:
    episode = db.get(Episode, episode_id)
    project = episode.project

    content_summary = _get_video_content_summary(episode_id, model, client, db)

    template = (
        db.query(ThumbnailTemplate)
        .filter(ThumbnailTemplate.project_id == project.id)
        .order_by(ThumbnailTemplate.id.desc())
        .first()
    )
    if template is None:
        template = _generate_new_template(
            project, genre, series_context or content_summary, model, client, db
        )

    episode_label = ""
    if project.series_name and episode.episode_number:
        episode_label = f"Tập {episode.episode_number}"

    content_hint = f" Nội dung video: {content_summary}." if content_summary else ""
    prompt = f"{template.style_prompt}. {template.layout_description}.{content_hint} {episode_label}".strip()
    return prompt.strip(". ")


def _generate_new_template(
    project: Project, genre: str, series_context: str | None, model: str, client, db: Session
) -> ThumbnailTemplate:
    context_part = ""
    if series_context:
        context_part = f", bối cảnh/nội dung: {series_context}"

    system_prompt = (
        "Bạn là giám đốc nghệ thuật thiết kế thumbnail YouTube. "
        f"Đề xuất 1 style/bố cục thumbnail cho video thể loại '{genre}'"
        + context_part
        + ". "
        "Style phải PHÙ HỢP với nội dung thực tế của video (nếu có bối cảnh). "
        'Trả lời CHỈ bằng JSON: {"style_prompt": "mô tả phong cách hình ảnh, màu sắc, ánh sáng, '
        'chủ thể chính PHÙ HỢP nội dung video cho AI image generator", '
        '"layout_description": "mô tả bố cục, vị trí đặt text nếu cần"}'
    )
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": system_prompt}],
        response_format={"type": "json_object"},
    )
    data = json.loads(response.choices[0].message.content)
    template = ThumbnailTemplate(
        project_id=project.id, style_prompt=data["style_prompt"], layout_description=data["layout_description"]
    )
    db.add(template)
    db.commit()
    return template
