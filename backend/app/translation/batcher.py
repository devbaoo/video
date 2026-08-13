from dataclasses import dataclass

from app.stt.base import TranscriptionSegment as SrtLine

__all__ = ["SrtLine", "TranslationBatch", "build_batches"]


@dataclass
class TranslationBatch:
    lines: list[SrtLine]
    context_before: list[str]
    context_after: list[str]


def build_batches(
    all_lines: list[SrtLine],
    already_translated: dict[int, str],
    batch_size: int,
    context_size: int,
) -> list[TranslationBatch]:
    pending_positions = [pos for pos, line in enumerate(all_lines) if line.index not in already_translated]

    batches = []
    for chunk_start in range(0, len(pending_positions), batch_size):
        chunk_positions = pending_positions[chunk_start : chunk_start + batch_size]
        first_pos, last_pos = chunk_positions[0], chunk_positions[-1]

        context_before = [
            all_lines[pos].text for pos in range(max(0, first_pos - context_size), first_pos)
        ]
        context_after = [
            all_lines[pos].text
            for pos in range(last_pos + 1, min(len(all_lines), last_pos + 1 + context_size))
        ]
        batches.append(
            TranslationBatch(
                lines=[all_lines[pos] for pos in chunk_positions],
                context_before=context_before,
                context_after=context_after,
            )
        )
    return batches
