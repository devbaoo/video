from app.translation.batcher import SrtLine, build_batches


def _make_lines(n: int) -> list[SrtLine]:
    return [SrtLine(index=i + 1, start_seconds=float(i), end_seconds=float(i + 1), text=f"line{i + 1}") for i in range(n)]


def test_build_batches_splits_into_batch_size_chunks():
    lines = _make_lines(25)

    batches = build_batches(lines, already_translated={}, batch_size=10, context_size=2)

    assert [len(b.lines) for b in batches] == [10, 10, 5]
    assert [line.index for line in batches[0].lines] == list(range(1, 11))
    assert [line.index for line in batches[2].lines] == list(range(21, 26))


def test_build_batches_skips_already_translated_lines():
    lines = _make_lines(25)
    already_translated = {i: f"cached{i}" for i in range(5, 15)}  # index 5..14 đã cache

    batches = build_batches(lines, already_translated, batch_size=10, context_size=2)

    all_indices = [line.index for batch in batches for line in batch.lines]
    assert all_indices == [1, 2, 3, 4, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25]
    for index in already_translated:
        assert index not in all_indices


def test_build_batches_context_no_negative_or_out_of_bound_index():
    lines = _make_lines(5)

    batches = build_batches(lines, already_translated={}, batch_size=2, context_size=2)

    assert len(batches) == 3
    # batch đầu (index 1,2): không có context trước (vị trí âm), context sau lấy đúng 2 dòng
    assert batches[0].context_before == []
    assert batches[0].context_after == ["line3", "line4"]
    # batch cuối (index 5): context trước lấy đúng 2 dòng, không có context sau (vượt biên)
    assert batches[2].context_before == ["line3", "line4"]
    assert batches[2].context_after == []
