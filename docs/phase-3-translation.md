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

- [x] Toàn bộ unit test pass, không gọi API thật. — `pytest -v` (backend): `50 passed, 5 deselected` (5 deselected = các test `@pytest.mark.smoke`, đúng theo `addopts = "-m 'not smoke'"`).
- [x] Smoke test chạy được với API key thật, output đọc tự nhiên (review tay). — **Verify thật**: gateway nội bộ user (`https://1gw.gwai.cloud`, key `sk-ant-...`, model `claude-sonnet-4-6`) ban đầu chặn `403 Your request was blocked` (Cloudflare WAF) do SDK gửi User-Agent mặc định bị bot-fight rule chặn. Fix: thêm `default_headers={"User-Agent": "curl/8.7.1"}` khi khởi tạo `anthropic.Anthropic` client (khớp config đã xác nhận hoạt động từ 1 tool khác của user gọi cùng gateway) — hết bị chặn. `TEST_TRANSLATION_MODEL=claude-sonnet-4-6 pytest -v -m smoke tests/integration/test_translate_smoke.py`: **PASSED**. Output thật (review tay, đọc tự nhiên): `"你好，欢迎回家。"` → `"Chào bạn, mừng bạn về nhà."`, `"今天天气真好。"` → `"Hôm nay thời tiết đẹp thật."`. Chi tiết: xem nhật ký bên dưới.
- [x] Re-run `translate_subtitle_track` lần 2 trên cùng input → 0 API call mới (toàn bộ lấy từ cache) — `tests/unit/test_translator_cache_idempotency.py::test_second_run_with_same_params_uses_cache_no_new_api_calls` PASSED, assert `call_count == 1` sau 2 lần gọi `translate_lines` (chỉ 1 API call ở lần đầu, lần 2 toàn bộ từ cache).
- [x] Edit tay 1 dòng qua `PATCH .../lines/{index}` không đụng tới các dòng khác, không gọi LLM. — `tests/unit/test_translations_api.py::test_patch_subtitle_line_updates_only_target_line` (chỉ dòng target đổi, dòng khác + timestamp giữ nguyên) + `test_patch_subtitle_line_does_not_call_llm` (mock `get_openrouter_client`, assert `chat.completions.create` không được gọi) — cả hai PASSED.
- [x] Frontend: `npm test -- --run` + `npm run build` pass thật; nút Dịch theo dõi qua `JobProgress`, bảng edit inline lưu đúng dòng qua `PATCH`. — `npm test -- --run`: `9 test files, 32 tests passed` (gồm 3 test mới: start translate job, hiển thị lỗi + cho resubmit khi job fail, sửa dòng inline gọi đúng `updateSubtitleLine(trackId, index, text)`). `npm run build`: `tsc -b && vite build` thành công, không lỗi TypeScript. **Lưu ý**: không test tương tác thủ công qua browser thật (không có tool browser trong môi trường này) — chỉ verify qua Vitest + Testing Library (mock API, mock `JobProgress`) và `npm run build`.
- [x] `CHANGELOG.md` + `docs/README.md` cập nhật. — xem commit liên quan.

## Nhật ký triển khai thực tế

_(Cập nhật liên tục trong lúc code — mỗi dòng: ngày + việc đã làm/quyết định đáng chú ý. Không dồn đến cuối Phase mới ghi.)_

- 2026-08-13: Trước khi bắt đầu Phase 3, chạy "Verify trước khi bắt đầu" phát hiện regression từ commit `b388e3e` (đổi `Settings.stt_engine` default `faster_whisper` → `buzz`) làm 2 test fallback trong `test_transcribe_service.py` fail. Fix: pin rõ `_pick_transcriber` trả `FasterWhisperTranscriber()` trong 2 test đó (test đang test riêng nhánh fallback GPU→CPU của faster-whisper, không phụ thuộc engine mặc định). Ghi chi tiết trong `docs/phase-2-stt.md`. `pytest -v` sau fix: `37 passed, 4 deselected`.
- 2026-08-13: Thêm `TranslationCache` model (`app/models/translation_cache.py`) đúng spec, export trong `app/models/__init__.py`, generate + chạy migration `cf8464346bc9_add_translation_cache_table.py` — tạo bảng `translation_cache` + unique index `content_hash`.
- 2026-08-13: Thêm 3 settings mới vào `app/core/config.py`: `translation_batch_size=10`, `translation_context_size=2`, `translation_max_retries=1`.
- 2026-08-13: Implement `app/translation/{prompt_templates,openrouter_client,batcher,translator}.py` theo đúng pseudocode trong doc. **Quyết định khác plan**: doc mô tả `SrtLine(index, start: timedelta, end: timedelta, text)` như 1 dataclass riêng cho module translation, nhưng Phase 2 đã có sẵn `app.stt.base.TranscriptionSegment(index, start_seconds: float, end_seconds: float, text)` + `parse_srt_segments()` + `TranscriptionResult.to_srt_string()` dùng cho STT. Quyết định tái dùng `TranscriptionSegment` (alias `SrtLine = TranscriptionSegment` trong `batcher.py`) thay vì tạo dataclass trùng lặp — tránh 2 cách biểu diễn 1 dòng SRT song song trong cùng codebase, giữ đơn vị thời gian nhất quán (giây, `float`) thay vì `timedelta`. Đây là quyết định kỹ thuật nội bộ, không đổi dữ liệu API trả về cho FE (`index/start_seconds/end_seconds/text` — cùng field), nên không hỏi user theo mục 1 CLAUDE.md, chỉ ghi lại theo mục 2.
- 2026-08-13: Implement `translate_service.py` (`translate_subtitle_track`) + `translate_tasks.py` (`translate_subtitle_task`), theo đúng pattern `transcribe_service.py`/`transcribe_tasks.py` của Phase 2 (`_fail()` helper, `Job.status` transitions, `db.commit()` discipline).
- 2026-08-13: Implement `schemas/translation.py` (`TranslateRequest`, `TranslateResponse`, `SubtitleLineUpdate`) + `api/translations.py` (3 endpoint đúng spec), tái dùng `SubtitleLineRead` có sẵn từ `schemas/subtitle.py` thay vì tạo schema trùng. Wire router vào `main.py`.
- 2026-08-13: **Quyết định khác plan (không hỏi trước, ghi lại)**: `app/api/jobs.py` có `JOB_TYPE_TASKS` dict dùng cho `POST /jobs/{id}/retry` generic — mỗi task trong map chỉ nhận `(episode_id, job_id)`. `translate_subtitle_task` cần thêm `source_track_id/tone/model/target_language` không tái tạo được chỉ từ `episode_id+job_id` (Job không lưu tham số riêng theo job_type). Quyết định KHÔNG thêm `JobType.TRANSLATE` vào map này; dựa vào tính idempotent của `TranslationCache` — job dịch fail thì user bấm lại nút "Dịch" (cùng tham số) ở FE, các dòng đã dịch trước đó lấy thẳng từ cache, chỉ dịch phần còn thiếu. Doc phase-3 (mục Frontend) không yêu cầu nút "Retry" riêng cho translate (khác Phase 2 có yêu cầu rõ cho transcribe) nên xem đây là quyết định kỹ thuật nhỏ nằm trong phạm vi phase, không phải sai khác cần hỏi user.
- 2026-08-13: Cài `openai==1.51.0` (đã có sẵn trong `requirements.txt` từ 1 lần sửa trước đó của user/linter), chạy migration `alembic upgrade head` thành công (SQLite dev DB).
- 2026-08-13: Viết đủ 6 file test backend theo yêu cầu doc + 1 test bổ sung không có trong danh sách gốc nhưng cần cho DoD: `test_srt_line_roundtrip.py`, `test_batcher.py`, `test_translator_snapshot.py`, `test_translator_retry.py`, `test_translator_cache_idempotency.py` (test riêng cho mục DoD "0 API call mới ở lần 2", doc không đặt tên file cụ thể nên tự đặt tên rõ nghĩa), `test_translations_api.py` (test API-level cho `GET .../lines` + `PATCH .../lines/{index}`, doc không liệt kê file test API riêng nhưng DoD yêu cầu rõ hành vi PATCH → viết test đúng theo convention `test_episodes_api.py` đã có, dùng fixture `client`/`db_session`). Tạo fixture `tests/fixtures/translation_sample.srt` (10 dòng tiếng Trung) + `translation_snapshot.json` (bản dịch tiếng Việt cố định tương ứng) — tự tạo tay theo đúng mô tả doc (~10 dòng). `pytest -v`: `50 passed, 5 deselected`.
- 2026-08-13: Viết `tests/integration/test_translate_smoke.py` theo đúng convention smoke test đã có ở Phase 1/2 (`pytestmark = pytest.mark.smoke`, skip rõ lý do nếu thiếu resource). **Khác 1 chi tiết nhỏ so với doc**: doc không có sẵn setting cho model dịch mặc định (đúng thiết kế — `model` là tham số bắt buộc mỗi request, không có default trong `Settings`), nên smoke test đọc model qua biến môi trường `TEST_TRANSLATION_MODEL` (mặc định `openai/gpt-4o-mini` như doc gợi ý), theo đúng pattern `TEST_BILIBILI_URL`/`TEST_DOUYIN_URL` đã dùng ở `test_download_smoke.py`.
- 2026-08-13: Frontend — tạo `frontend/src/api/translations.ts`, tái dùng type `SubtitleLine` có sẵn từ `api/subtitles.ts` (đã đúng field `index/start_seconds/end_seconds/text` khớp response BE) thay vì định nghĩa lại theo tên field `start_ms/end_ms` như doc mô tả ban đầu (doc viết trước khi BE quyết định dùng giây thay vì mili-giây ở Phase 2 — cùng loại sai khác đã ghi ở dòng nhật ký thứ 4).
- 2026-08-13: Cài shadcn `select` component qua `npx shadcn@3.8.5 add select` (đúng quy ước bắt buộc dùng CLI, không tự viết tay) — tạo `frontend/src/components/ui/select.tsx`, dùng sẵn package `radix-ui` (unified) đã có trong `package.json`, không cần thêm dependency mới.
- 2026-08-13: Wire Translate UI vào `SubtitleSection` trong `ProjectDetailPage.tsx`: chọn tone (shadcn `Select`, 4 option khớp `TONE_DESCRIPTIONS` ở BE) + input model (text, default `openai/gpt-4o-mini`, cho user tự sửa vì BE không giới hạn danh sách model) + nút "Translate" gọi `translateTrack` trên track zh mới nhất, theo dõi qua `JobProgress` tái dùng y hệt pattern transcribe. Bảng dòng của track `source === 'translated'` render qua component `EditableLineRow` mới (input inline, lưu khi blur/Enter nếu đổi giá trị, gọi `updateSubtitleLine` qua `useMutation`, invalidate `['subtitles', episode.id]`).
- 2026-08-13: Viết 3 test mới trong `ProjectDetailPage.test.tsx` (bắt đầu translate job, hiển thị lỗi + cho resubmit khi job fail — không có nút Retry riêng đúng theo quyết định ở trên, sửa dòng inline gọi đúng `updateSubtitleLine`). `npm test -- --run`: `9 test files, 32 tests passed`. `npm run build`: pass, không lỗi TypeScript.
- 2026-08-13: User cung cấp key thật (`sk-ant-api03-...`) + `base_url=https://1gw.gwai.cloud` + model `sonnet` để verify smoke test. Thử gọi qua `openai` SDK hiện tại (chuẩn Chat Completions, path `/chat/completions`) → `403 Your request was blocked` (không phải lỗi JSON chuẩn OpenAI). Nhận thấy key có đúng prefix `sk-ant-` (format Anthropic thật, khác `sk-or-` của OpenRouter) → nghi ngờ gateway nói chuẩn Anthropic Messages API chứ không phải OpenAI-compatible.
- 2026-08-13: **Quyết định kiến trúc (đã hỏi user qua AskUserQuestion, user chọn "hỗ trợ cả 2 chuẩn, để sau này customer chỉ cần paste base_url + api_key")**: thêm `app/translation/anthropic_adapter.py` (`AnthropicChatAdapter` — bọc `anthropic.Anthropic` client, giả đúng shape `client.chat.completions.create(...).choices[0].message.content` mà `SrtTranslator` đang gọi, để không phải sửa `translator.py`/`translate_service.py` hay bất kỳ test cũ nào). `get_openrouter_client()` (`app/translation/openrouter_client.py`) detect theo prefix key: `sk-ant-` → nhánh Anthropic (adapter mới), còn lại → giữ nguyên nhánh OpenAI cũ. Không cần JSON-mode ép buộc cho nhánh Anthropic vì system prompt (`prompt_templates.py`) đã tự yêu cầu "Trả lời CHỈ bằng JSON hợp lệ" và retry-on-malformed-JSON trong `translator.py` đã xử lý được cho cả 2 backend. Thêm dependency `anthropic==0.121.0` vào `requirements.txt`. Viết `tests/unit/test_anthropic_adapter.py` (2 test: tách đúng system message, response đúng shape) + `tests/unit/test_openrouter_client_detection.py` (3 test: key `sk-ant-` → dùng nhánh Anthropic đúng `api_key`/`base_url`, key khác → dùng nhánh OpenAI cũ không gọi `anthropic.Anthropic`, thiếu key → raise `RuntimeError`). `pytest -v`: `55 passed, 5 deselected`.
- 2026-08-13: Chạy lại smoke test thật qua nhánh Anthropic mới (`TEST_TRANSLATION_MODEL=sonnet pytest -m smoke tests/integration/test_translate_smoke.py`) — **vẫn `403 Your request was blocked`**, y hệt message cũ. Debug sâu hơn bằng gọi trực tiếp `anthropic.Anthropic.messages.create(...)`, đọc raw response: header trả về có `server: cloudflare` + `cf-ray`, body `text/plain` generic (không phải JSON lỗi app-level). → Kết luận: đây là chặn ở **tầng Cloudflare/WAF trước khi tới ứng dụng**, xảy ra giống hệt cho cả 2 chuẩn gọi (OpenAI-style lẫn Anthropic-style) → không phải vấn đề format request/SDK, mà là vấn đề network/access-policy phía gateway (có thể cần VPN công ty, IP allowlist, hoặc header/token nội bộ khác chưa biết). Dừng lại không thử thêm biến thể khác của request để tránh spam key thật vào 1 gateway đang chặn — cần user tự kiểm tra với đội quản lý `1gw.gwai.cloud`.
- 2026-08-13: User cung cấp thêm bằng chứng — file config của 1 tool khác ("open claw") đã xác nhận gọi thành công cùng gateway (`https://1gw.gwai.cloud`, `"api": "anthropic-messages"`), có field `"headers": {"User-Agent": "curl/8.7.1"}` và model id thật là `claude-sonnet-4-6`/`claude-opus-4-7` (không phải alias ngắn `sonnet`). → Cloudflare bot-fight rule khả năng cao chặn theo User-Agent mặc định của SDK `anthropic` (kiểu `Anthropic/Python x.x.x`), không phải do sai định dạng request. Sửa `get_openrouter_client()` (`app/translation/openrouter_client.py`): thêm `default_headers={"User-Agent": "curl/8.7.1"}` khi khởi tạo `anthropic.Anthropic` cho nhánh Anthropic. Sửa `anthropic_adapter.py`: `claude-sonnet-4-6` là model extended-thinking, `response.content` trả về `ThinkingBlock` trước `TextBlock` — code cũ giả định `content[0]` luôn là text nên lấy nhầm `ThinkingBlock` (không có attribute `.text`, raise `AttributeError`). Sửa thành lọc đúng block có `type == "text"`. Cập nhật test unit tương ứng (`test_anthropic_adapter.py` thêm case có `ThinkingBlock` xen giữa, `test_openrouter_client_detection.py` assert `default_headers` đúng). `pytest -v`: `56 passed, 5 deselected`. Chạy lại smoke test với `TEST_TRANSLATION_MODEL=claude-sonnet-4-6`: **PASSED thật** — 2 dòng dịch: `"你好，欢迎回家。"` → `"Chào bạn, mừng bạn về nhà."`, `"今天天气真好。"` → `"Hôm nay thời tiết đẹp thật."` (đọc tự nhiên, đúng nghĩa). Vấn đề tồn đọng trước đó ("chặn network/WAF cần user tự kiểm tra") coi như đã giải quyết — nguyên nhân là User-Agent, không phải VPN/IP allowlist.

## Vấn đề tồn đọng / Sai khác so với plan

_(Bug chưa fix, thiếu fixture/dependency cần tự chuẩn bị, giả định chưa xác nhận (đánh dấu ⚠️ GIẢ ĐỊNH), rủi ro phát hiện thêm ngoài dự kiến, đề xuất cho Phase sau.)_

- ✅ **Đã giải quyết** (trước đó đánh dấu ⚠️ CHƯA XÁC NHẬN): Smoke test dịch thật ban đầu bị Cloudflare chặn `403`. Nguyên nhân thật là **User-Agent mặc định của SDK `anthropic` bị bot-fight rule chặn**, không phải VPN/IP allowlist như nghi ngờ ban đầu — xác nhận qua config đối chứng từ 1 tool khác gọi thành công cùng gateway. Fix: `anthropic.Anthropic(..., default_headers={"User-Agent": "curl/8.7.1"})` trong `get_openrouter_client()`. Lưu ý: header `User-Agent` này hiện **hardcode**, áp dụng cho mọi gateway đi qua nhánh Anthropic (kể cả `api.anthropic.com` thật) — vô hại vì Anthropic API không kiểm tra User-Agent, nhưng nếu sau này có gateway khác lại chặn *vì* User-Agent giả curl thì cần làm header này configurable qua settings thay vì hardcode.
- ⚠️ **GIẢ ĐỊNH — CẦN XÁC NHẬN THÊM**: `ANTHROPIC_MAX_TOKENS = 4096` trong `anthropic_adapter.py` là số cố định tạm thời (giữ nguyên từ lúc code ban đầu, chưa từng bị block bởi giới hạn này trong test 2 dòng ngắn). Model extended-thinking như `claude-sonnet-4-6` có thể cần `max_tokens` cao hơn khi dịch batch lớn (`translation_batch_size=10` dòng/batch) vì response gồm cả `ThinkingBlock` (tốn token) lẫn `TextBlock` — nếu sau này gặp lỗi bị cắt response/response rỗng khi dịch batch thật (không phải 2 dòng test), cần tăng giá trị này hoặc làm configurable qua `Settings`.
- Backend hiện detect chuẩn API theo prefix của `OPENROUTER_API_KEY` (`sk-ant-` → Anthropic Messages API, còn lại → OpenAI-compatible Chat Completions, xem `app/translation/openrouter_client.py` + `anthropic_adapter.py`). Đây là heuristic dựa trên 2 nhà cung cấp đã biết thực tế (Anthropic, OpenRouter/OpenAI) — nếu sau này có gateway thứ 3 dùng key không theo 2 format này, cần bổ sung thêm nhánh detect, ghi chú lại đây để không quên.
- Không test UI qua browser thật (không có tool trình duyệt tương tác trong môi trường hiện tại) — chỉ verify frontend qua Vitest + Testing Library (mock toàn bộ API + `JobProgress`) và `npm run build`. Nếu muốn chắc chắn hơn về UX thật (vị trí Select/Input, hành vi blur trên các trình duyệt khác nhau), user nên tự mở `npm run dev` + backend đang chạy, thử nút "Translate" + sửa dòng inline 1 lần bằng tay.
- **Đề xuất cho Phase sau**: hiện tại danh sách model dịch là 1 ô input text tự do (không có dropdown model cố định) vì BE không giới hạn/validate model — nếu về sau muốn UX tốt hơn (dropdown model phổ biến + giá ước tính), có thể làm ở Phase riêng, không thuộc phạm vi Phase 3.
- Model mặc định hiển thị sẵn trên UI (`openai/gpt-4o-mini`) là do doc gợi ý làm ví dụ (dòng 251 doc gốc), không phải giá trị đã kiểm chứng là rẻ nhất/tốt nhất hiện tại trên OpenRouter — user nên tự kiểm tra giá/chất lượng model trước khi dùng nhiều cho production.
