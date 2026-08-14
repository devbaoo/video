import json

from sqlalchemy.orm import Session

from app.models.episode import Episode
from app.models.project import Project
from app.models.thumbnail_template import ThumbnailTemplate


def get_or_create_thumbnail_prompt(
    episode_id: int, genre: str, series_context: str | None, model: str, client, db: Session
) -> str:
    episode = db.get(Episode, episode_id)
    project = episode.project

    template = (
        db.query(ThumbnailTemplate)
        .filter(ThumbnailTemplate.project_id == project.id)
        .order_by(ThumbnailTemplate.id.desc())
        .first()
    )
    if template is None:
        template = _generate_new_template(project, genre, series_context, model, client, db)

    episode_label = f"Episode {episode.episode_number}" if episode.episode_number else ""
    return f"{template.style_prompt}. {template.layout_description}. {episode_label}".strip(". ")


def _generate_new_template(
    project: Project, genre: str, series_context: str | None, model: str, client, db: Session
) -> ThumbnailTemplate:
    system_prompt = (
        "Bạn là giám đốc nghệ thuật thiết kế thumbnail YouTube cho series phim ngắn. "
        f"Đề xuất 1 style/bố cục thumbnail nhất quán cho series thể loại '{genre}'"
        + (f", bối cảnh: {series_context}" if series_context else "")
        + ". "
        'Trả lời CHỈ bằng JSON: {"style_prompt": "mô tả phong cách hình ảnh, màu sắc, ánh sáng cho AI '
        'image generator (DALL-E/Midjourney)", "layout_description": "mô tả bố cục, vị trí đặt số tập, '
        'vị trí nhân vật/text"}'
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
