TONE_DESCRIPTIONS = {
    "neutral": "trung tính, rõ ràng, tự nhiên",
    "romance": "ngôn tình, lãng mạn, nhẹ nhàng, giàu cảm xúc",
    "comedy": "hài hước, dí dỏm, gần gũi đời thường",
    "action": "hành động, dồn dập, câu ngắn mạnh mẽ",
}


def build_system_prompt(tone: str, keep_names_untranslated: bool = True) -> str:
    name_rule = (
        "giữ nguyên tên riêng gốc hoặc phiên âm Hán-Việt quen thuộc nếu có"
        if keep_names_untranslated
        else "phiên âm tên riêng sang tiếng Việt tự nhiên"
    )
    return (
        "Bạn là biên dịch phụ đề chuyên nghiệp Trung-Việt cho nội dung giải trí (phim ngắn/video).\n"
        f"Giọng văn: {TONE_DESCRIPTIONS.get(tone, tone)}.\n"
        "Yêu cầu bắt buộc:\n"
        "- Dịch thoát ý tự nhiên, KHÔNG dịch từng chữ máy móc (word-by-word).\n"
        "- Giữ độ dài câu tiếng Việt tương đối gần bản gốc (không thêm/bớt ý) vì bản dịch dùng để lồng "
        "tiếng khớp thời lượng gốc.\n"
        f"- Tên riêng: {name_rule}.\n"
        "- Xử lý lỗi ASR (speech-to-text): bản gốc có thể chứa chữ Hán sai do đồng âm/cận âm "
        "(ví dụ: 鸥腿→鸡腿, 汉坡→汉堡, 杂鸩→炸鸡, 产品→餐厅). "
        "Khi gặp từ/cụm vô nghĩa, SUY LUẬN nghĩa đúng từ ngữ cảnh rồi dịch theo đó.\n"
        "- CẤM TUYỆT ĐỐI: KHÔNG được để lại bất kỳ ký tự chữ Hán (中文字符) nào trong bản dịch. "
        "Mỗi phần tử trong mảng translations PHẢI là tiếng Việt thuần túy — không một chữ Hán nào, "
        "kể cả khi gốc bị noise hoặc vô nghĩa (hãy đoán/diễn giải thay vì copy nguyên ký tự Hán).\n"
        "- Các dòng NGỮ CẢNH chỉ để hiểu mạch truyện, KHÔNG dịch lại, KHÔNG đưa vào kết quả.\n"
        "- Trả lời CHỈ bằng JSON hợp lệ, không thêm text ngoài JSON: "
        '{"translations": ["...", "...", ...]} với ĐÚNG số phần tử bằng số dòng cần dịch, đúng thứ tự.'
    )


def build_user_prompt(
    context_before: list[str], lines_to_translate: list[str], context_after: list[str]
) -> str:
    parts = []
    if context_before:
        parts.append("[NGỮ CẢNH TRƯỚC]\n" + "\n".join(context_before))
    numbered = "\n".join(f"{i + 1}. {line}" for i, line in enumerate(lines_to_translate))
    parts.append(f"[CẦN DỊCH] (đánh số 1..{len(lines_to_translate)})\n{numbered}")
    if context_after:
        parts.append("[NGỮ CẢNH SAU]\n" + "\n".join(context_after))
    return "\n\n".join(parts)
