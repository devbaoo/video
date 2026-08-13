# Phase 3 — Dịch SRT (Trung → Việt) qua LLM API

## Verify trước khi bắt đầu

```bash
cd backend && ./.venv/Scripts/python.exe -m pytest -v
```

## Mục tiêu

Dịch `.srt` tiếng Trung → tiếng Việt tự nhiên, giữ timestamp, cho phép chọn tone, cache để tiết kiệm chi phí API, cho edit tay từng dòng.

## Cài thêm dependency

```
openai==1.51.0
```
(Dùng SDK này trỏ `base_url` sang OpenRouter — không cần SDK riêng.)

## Settings mới

```python
# openrouter_api_key, openrouter_base_url đã có sẵn từ Phase 0 — user set trong backend/.env,
# KHÔNG lưu vào DB, KHÔNG có ô nhập trên UI ghi xuống DB (tránh log/lộ key).
translation_batch_size: int = 10
translation_context_size: int = 2       # số dòng trước/sau lấy làm ngữ cảnh, không dịch lại
translation_max_retries: int = 1         # số lần thử lại khi model trả sai số lượng dòng
```

## Data model mới — `TranslationCache`

Thêm file `app/models/translation_cache.py`:
```python
class TranslationCache(TimestampMixin, Base):
    __tablename__ = "translation_cache"
    id: Mapped[int] = mapped_column(primary_key=True)
    content_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    source_text: Mapped[str] = mapped_column(Text, nullable=False)
    translated_text: Mapped[str] = mapped_column(Text, nullable=False)
    tone: Mapped[str] = mapped_column(String(50), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    target_language: Mapped[str] = mapped_column(String(10), nullable=False)
```
`content_hash = sha256(f"{source_text}|{tone}|{model}|{target_language}".encode()).hexdigest()`.

Thêm export trong `app/models/__init__.py`, rồi generate migration:
```bash
cd backend
./.venv/Scripts/python.exe -m alembic revision --autogenerate -m "add translation_cache table"
./.venv/Scripts/python.exe -m alembic upgrade head
```

## Cấu trúc file cần tạo

```
backend/app/
  translation/
    __init__.py
    prompt_templates.py     # build_system_prompt(tone, keep_names_untranslated)
    openrouter_client.py      # get_openrouter_client() -> openai.OpenAI(base_url=..., api_key=...)
    batcher.py                  # chia SrtLine[] thành batch kèm context, bỏ qua dòng đã có cache
    translator.py                 # SrtTranslator — orchestrate toàn bộ
  services/
    translate_service.py            # wrap SrtTranslator, ghi DB (SubtitleTrack, Job)
  tasks/
    translate_tasks.py
  api/
    translations.py                   # POST .../translate, GET .../lines, PATCH .../lines/{index}

backend/tests/unit/
  test_srt_line_roundtrip.py     # giữ timestamp/index sau dịch
  test_batcher.py                  # batch đúng size, context đúng, bỏ qua dòng đã cache
  test_translator_snapshot.py       # mock LLM trả cố định -> so khớp fixture snapshot
  test_translator_retry.py           # model trả sai số lượng dòng -> retry -> vẫn sai -> lỗi rõ ràng

backend/tests/integration/
  test_translate_smoke.py            # @pytest.mark.smoke — gọi OpenRouter thật, cần OPENROUTER_API_KEY

backend/tests/fixtures/
  translation_sample.srt              # file .srt mẫu cố định (bạn hoặc tôi tạo tay, vài dòng tiếng Trung)
  translation_snapshot.json            # output mong đợi khi dịch qua mock LLM cố định
```

## Chi tiết implementation

### 1. `app/translation/prompt_templates.py`

```python
TONE_DESCRIPTIONS = {
    "neutral": "trung tính, rõ ràng, tự nhiên",
    "romance": "ngôn tình, lãng mạn, nhẹ nhàng, giàu cảm xúc",
    "comedy": "hài hước, dí dỏm, gần gũi đời thường",
    "action": "hành động, dồn dập, câu ngắn mạnh mẽ",
}

def build_system_prompt(tone: str, keep_names_untranslated: bool = True) -> str:
    name_rule = ("giữ nguyên tên riêng gốc hoặc phiên âm Hán-Việt quen thuộc nếu có"
                 if keep_names_untranslated else "phiên âm tên riêng sang tiếng Việt tự nhiên")
    return (
        "Bạn là biên dịch phụ đề chuyên nghiệp Trung-Việt cho nội dung giải trí (phim ngắn/video).\n"
        f"Giọng văn: {TONE_DESCRIPTIONS.get(tone, tone)}.\n"
        "Yêu cầu bắt buộc:\n"
        "- Dịch thoát ý tự nhiên, KHÔNG dịch từng chữ máy móc (word-by-word).\n"
        "- Giữ độ dài câu tiếng Việt tương đối gần bản gốc (không thêm/bớt ý) vì bản dịch dùng để lồng "
        "tiếng khớp thời lượng gốc.\n"
        f"- Tên riêng: {name_rule}.\n"
        "- Các dòng NGỮ CẢNH (context) chỉ để hiểu mạch truyện, KHÔNG dịch lại, KHÔNG đưa vào kết quả.\n"
        "- Trả lời CHỈ bằng JSON hợp lệ, không thêm text ngoài JSON: "
        '{"translations": ["...", "...", ...]} với ĐÚNG số phần tử bằng số dòng cần dịch, đúng thứ tự.'
    )

def build_user_prompt(context_before: list[str], lines_to_translate: list[str], context_after: list[str]) -> str:
    # format rõ 3 khối: "[NGỮ CẢNH TRƯỚC]", "[CẦN DỊCH] (đánh số 1..N)", "[NGỮ CẢNH SAU]"
```

### 2. `app/translation/openrouter_client.py`

```python
def get_openrouter_client() -> "openai.OpenAI":
    settings = get_settings()
    if not settings.openrouter_api_key:
        raise RuntimeError("OPENROUTER_API_KEY chưa cấu hình trong .env")
    return openai.OpenAI(base_url=settings.openrouter_base_url, api_key=settings.openrouter_api_key)
```

### 3. `app/translation/batcher.py`

```python
@dataclass
class SrtLine:
    index: int
    start: timedelta
    end: timedelta
    text: str

@dataclass
class TranslationBatch:
    lines: list[SrtLine]           # dòng cần dịch trong batch này
    context_before: list[str]
    context_after: list[str]

def build_batches(
    all_lines: list[SrtLine],
    already_translated: dict[int, str],   # index -> bản dịch đã có (từ cache), bỏ qua khi build batch
    batch_size: int,
    context_size: int,
) -> list[TranslationBatch]:
    # lọc ra các line CHƯA có trong already_translated, chia thành cụm liên tiếp batch_size dòng,
    # context lấy từ all_lines gốc (kể cả dòng đã dịch) quanh vị trí batch, KHÔNG dịch lại context
```

### 4. `app/translation/translator.py`

```python
class TranslationError(Exception): ...

class SrtTranslator:
    def __init__(self, client, model: str, tone: str, target_language: str = "vi"):
        self.client, self.model, self.tone, self.target_language = client, model, tone, target_language

    def translate_lines(self, all_lines: list[SrtLine], db: Session) -> dict[int, str]:
        """Trả về {line.index: translated_text} cho toàn bộ all_lines (kể cả lấy từ cache)."""
        already = self._load_from_cache(all_lines, db)
        batches = build_batches(all_lines, already, get_settings().translation_batch_size,
                                 get_settings().translation_context_size)
        for batch in batches:
            translations = self._translate_batch_with_retry(batch)
            for line, text in zip(batch.lines, translations):
                already[line.index] = text
                self._save_to_cache(line.text, text, db)   # cache ngay từng dòng — re-run sau sẽ skip
        return already

    def _translate_batch_with_retry(self, batch: TranslationBatch) -> list[str]:
        for attempt in range(get_settings().translation_max_retries + 1):
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": build_system_prompt(self.tone)},
                    {"role": "user", "content": build_user_prompt(
                        batch.context_before, [l.text for l in batch.lines], batch.context_after)},
                ],
                response_format={"type": "json_object"},
            )
            try:
                parsed = json.loads(response.choices[0].message.content)
                translations = parsed["translations"]
            except (json.JSONDecodeError, KeyError, TypeError) as e:
                if attempt == get_settings().translation_max_retries:
                    raise TranslationError(f"LLM trả JSON không hợp lệ sau {attempt+1} lần thử: {e}") from e
                continue
            if len(translations) != len(batch.lines):
                if attempt == get_settings().translation_max_retries:
                    raise TranslationError(
                        f"LLM trả {len(translations)} dòng, cần {len(batch.lines)} — sai lệch sau "
                        f"{attempt+1} lần thử")
                continue
            return translations
        raise TranslationError("unreachable")
```
`_load_from_cache` / `_save_to_cache` dùng `content_hash = sha256(f"{text}|{tone}|{model}|{target_language}")` tra/ghi bảng `TranslationCache`.

### 5. `app/services/translate_service.py`

```python
def translate_subtitle_track(source_track_id: int, tone: str, model: str, target_language: str, db: Session, job_id: int) -> SubtitleTrack:
    # đọc SubtitleTrack gốc (source=ASR hoặc IMPORT, language=ZH) -> parse bằng `srt` -> list[SrtLine]
    # SrtTranslator.translate_lines(...) -> dict[index, text]
    # ghép lại thành .srt mới: GIỮ NGUYÊN start/end/index gốc, chỉ thay content
    # ghi file, tạo SubtitleTrack(language=VI, source=TRANSLATED)
    # cập nhật Job.status = SUCCESS / FAILED (nếu TranslationError ở batch nào đó, Job.error_message
    #   ghi rõ, nhưng các batch ĐÃ dịch trước đó vẫn nằm trong cache -> re-run job sẽ skip, chỉ dịch
    #   phần còn thiếu -> đúng yêu cầu idempotency)
```

### 6. API (`app/api/translations.py`)

```
POST  /subtitles/{track_id}/translate   {tone: str = "neutral", model: str, target_language: str = "vi"}
                                          -> tạo Job(job_type=TRANSLATE), enqueue, trả {job_id}
GET   /subtitles/{track_id}/lines        -> [{index, start_ms, end_ms, text}] (parse file thật, không cache)
PATCH /subtitles/{track_id}/lines/{index}  {text: str} -> sửa trực tiếp 1 dòng trong file .srt, KHÔNG gọi LLM,
                                             KHÔNG động vào TranslationCache (đây là bản người dùng tự sửa tay)
```

## Frontend

> Xem `docs/frontend-conventions.md` trước — quy ước UI/API-client/testing dùng chung cho mọi Phase. Mục này chỉ mô tả phần riêng của Phase 3.

- **`frontend/src/api/translations.ts`** — type `SubtitleLine` (`{index, start_ms, end_ms, text}`) khớp response `GET .../lines`; hàm `translateTrack(trackId, {tone, model, target_language})` (POST `.../translate` → `{job_id}`), `listLines(trackId)` (GET `.../lines`), `updateLine(trackId, index, text)` (PATCH `.../lines/{index}`).
- UI chọn tone (dropdown/select đơn giản: `neutral`/tone khác nếu backend định nghĩa thêm) + nút "Dịch" gọi `translateTrack`, theo dõi qua `JobProgress` (tái dùng) — khi terminal, invalidate query lines.
- Bảng edit từng dòng: hiển thị `listLines` dạng bảng (timestamp + text), mỗi dòng cho phép inline edit (click vào ô text → input/textarea → blur hoặc Enter gọi `updateLine` qua `useMutation`, invalidate lines sau khi lưu) — không cần thư viện bảng phức tạp (dùng `<table>`/shadcn `Table` thuần).

## Test cần viết

**`tests/unit/test_srt_line_roundtrip.py`**
- Input N dòng SRT → sau khi `translate_subtitle_track` với LLM mock trả bản dịch cố định → parse output, assert **index và timestamp khớp 100%** với input, chỉ `content` khác.

**`tests/unit/test_batcher.py`**
- 25 dòng, `batch_size=10` → 3 batch (10, 10, 5).
- `already_translated` chứa index 5-14 (đã cache) → batch chỉ chứa các dòng còn thiếu, không dịch lại dòng đã cache.
- Context lấy đúng `context_size` dòng trước/sau vị trí batch (kiểm tra ở batch đầu/cuối không lỗi index âm/vượt biên).

**`tests/unit/test_translator_snapshot.py`**
- Mock `client.chat.completions.create` trả `response.choices[0].message.content` cố định (JSON fixture) cho `translation_sample.srt` (~10 dòng) → so khớp với `translation_snapshot.json` đã lưu sẵn (assert `==` toàn bộ dict kết quả). Phát hiện regression khi đổi prompt/logic parse.

**`tests/unit/test_translator_retry.py`**
- Mock trả JSON có **8 phần tử thay vì 10** ở lần gọi đầu, rồi vẫn 8 phần tử ở lần retry → `translation_max_retries=1` → sau 2 lần gọi tổng cộng, raise `TranslationError` chứa số lượng kỳ vọng/thực tế trong message.
- Mock trả JSON không parse được ở lần đầu, đúng format ở lần retry → không raise, trả đúng kết quả (assert `client.chat.completions.create` được gọi đúng 2 lần).

**`tests/integration/test_translate_smoke.py`** (`@pytest.mark.smoke`, skip nếu thiếu `OPENROUTER_API_KEY` trong env)
- Dịch `translation_sample.srt` qua OpenRouter thật (chọn 1 model rẻ, VD `openai/gpt-4o-mini` hoặc tương đương có sẵn trên OpenRouter) → assert không có dòng rỗng, không lỗi JSON parse, review thủ công chất lượng (in ra log để đọc bằng mắt, không assert nội dung cụ thể vì LLM không deterministic).

## Lệnh verify khi xong

```bash
cd backend
./.venv/Scripts/python.exe -m alembic upgrade head       # có bảng translation_cache
./.venv/Scripts/python.exe -m pytest -v
OPENROUTER_API_KEY=sk-... ./.venv/Scripts/python.exe -m pytest -v -m smoke
cd ../frontend
npm test -- --run       # toàn bộ vitest FE phải pass
npm run build             # build production, TypeScript strict phải sạch
```

## Definition of Done

- [ ] Toàn bộ unit test pass, không gọi API thật.
- [ ] Smoke test chạy được với API key thật, output đọc tự nhiên (review tay).
- [ ] Re-run `translate_subtitle_track` lần 2 trên cùng input → 0 API call mới (toàn bộ lấy từ cache) — verify bằng cách đếm `client.chat.completions.create.call_count == 0` ở lần 2 trong 1 test riêng.
- [ ] Edit tay 1 dòng qua `PATCH .../lines/{index}` không đụng tới các dòng khác, không gọi LLM.
- [ ] Frontend: `npm test -- --run` + `npm run build` pass thật; nút Dịch theo dõi qua `JobProgress`, bảng edit inline lưu đúng dòng qua `PATCH`.
- [ ] `CHANGELOG.md` + `docs/README.md` cập nhật.

## Nhật ký triển khai thực tế

_(Cập nhật liên tục trong lúc code — mỗi dòng: ngày + việc đã làm/quyết định đáng chú ý. Không dồn đến cuối Phase mới ghi.)_

- (chưa có)

## Vấn đề tồn đọng / Sai khác so với plan

_(Bug chưa fix, thiếu fixture/dependency cần tự chuẩn bị, giả định chưa xác nhận (đánh dấu ⚠️ GIẢ ĐỊNH), rủi ro phát hiện thêm ngoài dự kiến, đề xuất cho Phase sau.)_

- (chưa có)
