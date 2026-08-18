import json
import re


class ContentGenerationError(Exception):
    pass


def _is_valid_name(name: str) -> bool:
    name = name.strip()
    if len(name) < 3:
        return False
    if "/" in name or "\\" in name:
        return False
    # Looks like a hex hash or random ID (e.g. "a3f9bc12_0001")
    if re.fullmatch(r"[0-9a-fA-F_\-]{8,}", name):
        return False
    return True


def _translate_title(name: str, model: str, client) -> str:
    response = client.chat.completions.create(
        model=model,
        messages=[
            {
                "role": "system",
                "content": (
                    "Dịch tên phim/series sang tiếng Việt. "
                    "Giữ nguyên tên riêng nếu đã phổ biến ở Việt Nam. "
                    "Chỉ trả lời tên đã dịch, không giải thích, không thêm dấu nháy."
                ),
            },
            {"role": "user", "content": name},
        ],
    )
    return response.choices[0].message.content.strip().strip('"').strip("'")


def _generate_title_from_srt(vi_srt_text: str, genre: str, model: str, client) -> str:
    system_prompt = (
        "Bạn là chuyên gia content YouTube/TikTok cho nội dung phim ngắn Vietsub/thuyết minh. "
        "Dựa vào nội dung phụ đề tiếng Việt bên dưới, viết title hấp dẫn "
        f"(dưới 100 ký tự, có yếu tố giật tít nhưng không sai sự thật) cho thể loại '{genre}'. "
        'Trả lời CHỈ bằng JSON: {"title": "..."}'
    )
    for attempt in range(2):
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": vi_srt_text[:6000]},
            ],
            response_format={"type": "json_object"},
        )
        try:
            return json.loads(response.choices[0].message.content)["title"]
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            if attempt == 1:
                raise ContentGenerationError(f"LLM trả JSON không hợp lệ: {e}") from e
    raise ContentGenerationError("unreachable")


def _generate_description(vi_srt_text: str, genre: str, model: str, client) -> str:
    system_prompt = (
        "Bạn là chuyên gia content YouTube/TikTok cho nội dung phim ngắn Vietsub/thuyết minh. "
        "Dựa vào nội dung phụ đề tiếng Việt bên dưới, viết description (2-4 câu, có gợi ý hashtag) "
        f"cho thể loại '{genre}'. "
        'Trả lời CHỈ bằng JSON: {"description": "..."}'
    )
    for attempt in range(2):
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": vi_srt_text[:6000]},
            ],
            response_format={"type": "json_object"},
        )
        try:
            return json.loads(response.choices[0].message.content)["description"]
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            if attempt == 1:
                raise ContentGenerationError(f"LLM trả JSON không hợp lệ: {e}") from e
    raise ContentGenerationError("unreachable")


def _generate_title_and_description_from_srt(
    vi_srt_text: str, genre: str, model: str, client
) -> tuple[str, str]:
    system_prompt = (
        "Bạn là chuyên gia content YouTube/TikTok cho nội dung phim ngắn Vietsub/thuyết minh. "
        "Dựa vào nội dung phụ đề tiếng Việt bên dưới, viết title hấp dẫn (dưới 100 ký tự, có yếu tố "
        f"giật tít nhưng không sai sự thật) và description (2-4 câu, có gợi ý hashtag) cho thể loại '{genre}'. "
        'Trả lời CHỈ bằng JSON: {"title": "...", "description": "..."}'
    )
    for attempt in range(2):
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": vi_srt_text[:6000]},
            ],
            response_format={"type": "json_object"},
        )
        try:
            data = json.loads(response.choices[0].message.content)
            return data["title"], data["description"]
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            if attempt == 1:
                raise ContentGenerationError(f"LLM trả JSON không hợp lệ: {e}") from e
    raise ContentGenerationError("unreachable")


def generate_title_description(
    vi_srt_text: str,
    genre: str,
    model: str,
    client,
    project_name: str | None = None,
    series_name: str | None = None,
    episode_number: int | None = None,
) -> tuple[str, str]:
    if project_name and _is_valid_name(project_name):
        translated = _translate_title(project_name, model, client)
        title = f"{translated} - Tập {episode_number}" if (series_name and episode_number) else translated
        description = _generate_description(vi_srt_text, genre, model, client)
    else:
        title, description = _generate_title_and_description_from_srt(vi_srt_text, genre, model, client)

    return title, description
