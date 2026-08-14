from app.subtitle.word_wrap import wrap_text


def test_short_text_stays_one_line():
    result = wrap_text("hello world", max_chars_per_line=34, max_lines=2)

    assert result.line_count == 1
    assert "\\N" not in result.text_with_breaks
    assert result.text_with_breaks == "hello world"
    assert result.exceeded_max_lines is False


def test_long_text_wraps_into_exactly_two_lines_without_cutting_words():
    text = "Toi rat vui hom nay Gap ban ngay mai nhe"
    result = wrap_text(text, max_chars_per_line=20, max_lines=2)

    assert result.line_count == 2
    lines = result.text_with_breaks.split("\\N")
    assert len(lines) == 2
    for line in lines:
        assert line == line.strip()
        for word in line.split(" "):
            assert word in text.split(" ")
    assert " ".join(lines).replace("  ", " ") == text
    assert result.exceeded_max_lines is False


def test_very_long_text_exceeds_max_lines_but_keeps_all_words():
    text = "mot hai ba bon nam sau bay tam chin muoi mot hai ba bon nam sau bay tam chin muoi"
    result = wrap_text(text, max_chars_per_line=10, max_lines=2)

    assert result.exceeded_max_lines is True
    assert result.line_count > 2
    rejoined = result.text_with_breaks.replace("\\N", " ")
    assert rejoined.split() == text.split()
