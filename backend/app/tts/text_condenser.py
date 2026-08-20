import json
import logging

logger = logging.getLogger(__name__)

BATCH_SIZE = 20  # max lines per LLM call to avoid timeout


def estimate_target_length(text: str, overflow_ratio: float) -> int:
    """Estimate target character count to fit within the time window."""
    shrink_factor = 1.0 / (1.0 + overflow_ratio)
    shrink_factor = max(0.50, shrink_factor)
    return max(10, int(len(text) * shrink_factor))


def _condense_one_batch(batch: list[dict], model: str, client) -> dict[int, str]:
    """Condense a single batch of lines via LLM."""
    lines_desc = "\n".join(
        f'{item["index"]}: "{item["text"]}" -> toi da {item["target_chars"]} ky tu'
        for item in batch
    )

    system_prompt = (
        "Ban la bien tap vien phu de. Rut gon cac cau tieng Viet "
        "de vua khung thoi gian, GIU NGUYEN Y NGHIA chinh.\n"
        "Quy tac:\n"
        "- Giu nguyen y chinh, bo tu thua/lap\n"
        "- Dung tu ngan hon neu co the\n"
        "- KHONG them thong tin moi\n"
        "- Cau van tu nhien khi doc thanh tieng\n"
        "- Moi cau PHAI ngan hon so ky tu toi da\n\n"
        'Tra loi CHI bang JSON: {"results": [{"index": N, "text": "cau rut gon"}, ...]}'
    )

    for attempt in range(2):
        try:
            response = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": lines_desc},
                ],
                response_format={"type": "json_object"},
            )
            data = json.loads(response.choices[0].message.content)
            results = {}
            for item in data.get("results", []):
                idx = item.get("index")
                text = item.get("text", "").strip()
                if idx is not None and text:
                    results[idx] = text
            return results
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            if attempt == 1:
                logger.warning(f"Text condenser batch failed: {e}")
                return {}

    return {}


def condense_lines_batch(
    lines_to_condense: list[dict], model: str, client
) -> dict[int, str]:
    """Condense Vietnamese subtitle lines in batches of BATCH_SIZE."""
    if not lines_to_condense:
        return {}

    all_results = {}
    for i in range(0, len(lines_to_condense), BATCH_SIZE):
        batch = lines_to_condense[i:i + BATCH_SIZE]
        logger.info(f"Condensing batch {i//BATCH_SIZE + 1}/{(len(lines_to_condense)-1)//BATCH_SIZE + 1} ({len(batch)} lines)")
        batch_results = _condense_one_batch(batch, model, client)
        all_results.update(batch_results)

    return all_results
