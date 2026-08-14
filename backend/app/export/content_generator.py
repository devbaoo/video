import json


class ContentGenerationError(Exception):
    pass


def generate_title_description(vi_srt_text: str, genre: str, model: str, client) -> tuple[str, str]:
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
