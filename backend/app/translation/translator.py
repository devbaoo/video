import hashlib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.translation_cache import TranslationCache
from app.translation.batcher import SrtLine, TranslationBatch, build_batches
from app.translation.prompt_templates import build_system_prompt, build_user_prompt

_CHINESE_RE = re.compile(r"[一-鿿]")


def _has_chinese_leak(translations: list[str]) -> bool:
    return any(_CHINESE_RE.search(t) for t in translations)


class TranslationError(Exception):
    pass


def _content_hash(text: str, tone: str, model: str, target_language: str) -> str:
    return hashlib.sha256(f"{text}|{tone}|{model}|{target_language}".encode()).hexdigest()


class SrtTranslator:
    def __init__(self, client, model: str, tone: str, target_language: str = "vi"):
        self.client = client
        self.model = model
        self.tone = tone
        self.target_language = target_language

    def translate_lines(self, all_lines: list[SrtLine], db: Session) -> dict[int, str]:
        already = self._load_from_cache(all_lines, db)
        settings = get_settings()
        batches = build_batches(
            all_lines, already, settings.translation_batch_size, settings.translation_context_size
        )
        if not batches:
            return already

        # API calls are I/O-bound and independent — run in parallel.
        # DB cache writes are sequential after collecting all results (session not thread-safe).
        n_workers = min(settings.translation_parallel_workers, len(batches))
        batch_translations: dict[int, tuple[TranslationBatch, list[str]]] = {}

        with ThreadPoolExecutor(max_workers=n_workers) as executor:
            future_to_idx = {
                executor.submit(self._translate_batch_with_retry, batch): i
                for i, batch in enumerate(batches)
            }
            for future in as_completed(future_to_idx):
                i = future_to_idx[future]
                batch_translations[i] = (batches[i], future.result())

        for i in sorted(batch_translations):
            batch, translations = batch_translations[i]
            for line, text in zip(batch.lines, translations):
                already[line.index] = text
                self._save_to_cache(line.text, text, db)

        return already

    def _load_from_cache(self, all_lines: list[SrtLine], db: Session) -> dict[int, str]:
        already: dict[int, str] = {}
        for line in all_lines:
            content_hash = _content_hash(line.text, self.tone, self.model, self.target_language)
            cached = db.query(TranslationCache).filter(TranslationCache.content_hash == content_hash).first()
            if cached is not None:
                already[line.index] = cached.translated_text
        return already

    def _save_to_cache(self, source_text: str, translated_text: str, db: Session) -> None:
        content_hash = _content_hash(source_text, self.tone, self.model, self.target_language)
        existing = db.query(TranslationCache).filter(TranslationCache.content_hash == content_hash).first()
        if existing is not None:
            return
        db.add(
            TranslationCache(
                content_hash=content_hash,
                source_text=source_text,
                translated_text=translated_text,
                tone=self.tone,
                model=self.model,
                target_language=self.target_language,
            )
        )
        db.commit()

    def _translate_batch_with_retry(self, batch: TranslationBatch) -> list[str]:
        settings = get_settings()
        max_retries = settings.translation_max_retries
        rate_limit_max = 5
        # Allow enough iterations for both JSON retries and rate-limit backoff.
        # With max_retries=1 and rate_limit_max=5, the old range(2) could be exhausted
        # entirely by rate-limit sleeps/continues, producing the useless "unreachable" error.
        total_attempts = max(max_retries + 1, rate_limit_max + 1)
        last_error: Exception | None = None
        # On Chinese-leak failure, escalate to fallback model for remaining attempts.
        current_model = self.model
        for attempt in range(total_attempts):
            try:
                response = self.client.chat.completions.create(
                    model=current_model,
                    messages=[
                        {"role": "system", "content": build_system_prompt(self.tone)},
                        {
                            "role": "user",
                            "content": build_user_prompt(
                                batch.context_before, [l.text for l in batch.lines], batch.context_after
                            ),
                        },
                    ],
                    response_format={"type": "json_object"},
                )
            except Exception as e:
                last_error = e
                err_str = str(e)
                is_rate_limit = (
                    "RateLimitError" in type(e).__name__
                    or ("429" in err_str and "Too Many Requests" in err_str)
                )
                if is_rate_limit and attempt < rate_limit_max:
                    wait = 2 ** (attempt + 2)
                    time.sleep(wait)
                    continue
                raise
            try:
                parsed = json.loads(response.choices[0].message.content)
                translations = parsed["translations"]
            except (json.JSONDecodeError, KeyError, TypeError) as e:
                last_error = e
                if attempt >= max_retries:
                    raise TranslationError(f"LLM trả JSON không hợp lệ sau {attempt + 1} lần thử: {e}") from e
                continue
            if len(translations) != len(batch.lines):
                if attempt >= max_retries:
                    raise TranslationError(
                        f"LLM trả {len(translations)} dòng, cần {len(batch.lines)} — sai lệch sau "
                        f"{attempt + 1} lần thử"
                    )
                continue
            if _has_chinese_leak(translations):
                last_error = TranslationError(f"{current_model} trả về tiếng Trung thay vì dịch")
                if attempt >= max_retries:
                    raise TranslationError(
                        f"LLM trả về tiếng Trung thay vì tiếng Việt sau {attempt + 1} lần thử"
                    )
                # Switch to fallback model on next attempt
                fallback = settings.translation_fallback_model
                if fallback and fallback != current_model:
                    current_model = fallback
                continue
            return translations
        err_detail = f": {last_error}" if last_error else ""
        raise TranslationError(f"Đã thử {total_attempts} lần nhưng vẫn thất bại{err_detail}")
