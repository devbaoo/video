# Phase 7 — Xuất video hoàn chỉnh + sinh Content

## Verify trước khi bắt đầu

```bash
cd backend && ./.venv/Scripts/python.exe -m pytest -v
```

## Mục tiêu

Ghép video (blur+burn từ Phase 4/5, nếu có) + audio thuyết minh (Phase 6, nếu có) → export file cuối; sinh title/description; sinh prompt thumbnail (tái sử dụng template theo series, KHÔNG gọi lại LLM khi đã có template).

## Cấu trúc file cần tạo

```
backend/app/
  export/
    __init__.py
    exporter.py                    # chọn asset tốt nhất, mux + encode cuối
    content_generator.py             # title/description qua LLM
    thumbnail_prompt_generator.py      # sinh MỚI (LLM) hoặc TÁI SỬ DỤNG (string format, KHÔNG gọi LLM)
  services/
    export_service.py
  tasks/
    export_tasks.py
  api/
    export.py                          # POST /episodes/{id}/export
  schemas/
    export_config.py                     # ExportConfig (pydantic)

backend/tests/unit/
  test_exporter_asset_selection.py    # priority BURNED > BLURRED > RAW
  test_content_generator.py             # mock LLM, validate JSON + retry (giống pattern Phase 3)
  test_thumbnail_template_reuse.py        # tập 1 tạo template (gọi LLM), tập 2 TÁI SỬ DỤNG (KHÔNG gọi LLM)

backend/tests/integration/
  test_export_e2e.py                       # @pytest.mark.smoke — full pipeline thật Phase 4→7 nối tiếp
```

## Chi tiết implementation

### 1. `app/schemas/export_config.py`

```python
class ExportConfig(BaseModel):
    video_codec: str = "libx264"
    video_bitrate: str = "6M"
    audio_bitrate: str = "192k"
    resolution: str | None = None    # None = giữ nguyên gốc, VD "1920:1080" nếu muốn downscale
    background_mode: Literal["keep_low", "mute"] = "keep_low"
    genre: str                        # dùng cho content generator + thumbnail prompt
    series_context: str | None = None  # mô tả ngắn series, dùng khi tạo thumbnail template mới
    model: str                        # model LLM dùng cho content generator + thumbnail prompt generator
```

> **Sai khác so với draft ban đầu**: draft gốc dùng hằng số `DEFAULT_CONTENT_MODEL` cứng trong code cho
> content/thumbnail generator, không có field `model` trong `ExportConfig`. Đã xác nhận với người dùng
> (2026-08-14): mọi chỗ gọi LLM khác trong codebase (`TranslateRequest.model` ở Phase 3, `voice` ở TTS
> Phase 6) đều bắt buộc người dùng tự nhập qua request, không có default cứng — để nhất quán, thêm
> field `model: str` (bắt buộc) vào `ExportConfig`, dùng chung cho cả `content_generator` lẫn
> `thumbnail_prompt_generator`. Toàn bộ pseudocode bên dưới dùng `config.model` thay vì
> `DEFAULT_CONTENT_MODEL`.

### 2. `app/export/exporter.py`

```python
_VIDEO_PRIORITY = [AssetType.BURNED_VIDEO, AssetType.BLURRED_VIDEO, AssetType.RAW_VIDEO]

def pick_best_video_asset(db: Session, episode_id: int) -> AssetFile:
    for asset_type in _VIDEO_PRIORITY:
        asset = (db.query(AssetFile).filter_by(episode_id=episode_id, asset_type=asset_type)
                 .order_by(AssetFile.id.desc()).first())
        if asset:
            return asset
    raise RuntimeError(f"Episode {episode_id}: không có video asset nào (raw/blurred/burned)")


def export_final_video(episode_id: int, config: ExportConfig, job_id: int, db: Session) -> Path:
    video_asset = pick_best_video_asset(db, episode_id)
    narration_asset = (db.query(AssetFile).filter_by(episode_id=episode_id, asset_type=AssetType.NARRATION_AUDIO)
                        .order_by(AssetFile.id.desc()).first())

    work_dir = get_episode_dir(episode_id)
    muxed_path = work_dir / "muxed_pre_encode.mp4"
    if narration_asset:
        mix_with_background(Path(video_asset.file_path), Path(narration_asset.file_path),
                             config.background_mode, muxed_path)   # tái dùng từ app/tts/audio_muxer.py
    else:
        muxed_path = Path(video_asset.file_path)   # không có thuyết minh -> giữ audio gốc, bỏ qua bước mux

    final_path = work_dir / "final_export.mp4"
    args = ["-i", str(muxed_path), "-c:v", config.video_codec, "-b:v", config.video_bitrate,
            "-c:a", "aac", "-b:a", config.audio_bitrate]
    if config.resolution:
        args += ["-vf", f"scale={config.resolution}"]
    args += [str(final_path)]

    duration = probe_video_metadata(Path(video_asset.file_path)).duration_seconds
    run_ffmpeg(args, total_duration_seconds=duration, on_progress=lambda p: _update_job_progress(db, job_id, p))
    return final_path
```

### 3. `app/export/content_generator.py` — tái dùng `openrouter_client` + pattern retry JSON từ Phase 3

```python
class ContentGenerationError(Exception): ...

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
            messages=[{"role": "system", "content": system_prompt},
                      {"role": "user", "content": vi_srt_text[:6000]}],   # cắt bớt nếu srt quá dài
            response_format={"type": "json_object"},
        )
        try:
            data = json.loads(response.choices[0].message.content)
            return data["title"], data["description"]
        except (json.JSONDecodeError, KeyError) as e:
            if attempt == 1:
                raise ContentGenerationError(f"LLM trả JSON không hợp lệ: {e}") from e
    raise ContentGenerationError("unreachable")
```

### 4. `app/export/thumbnail_prompt_generator.py`

```python
def get_or_create_thumbnail_prompt(episode_id: int, genre: str, series_context: str | None, model: str, client, db: Session) -> str:
    episode = db.get(Episode, episode_id)
    project = episode.project

    template = (db.query(ThumbnailTemplate).filter_by(project_id=project.id)
                .order_by(ThumbnailTemplate.id.desc()).first())
    if template is None:
        template = _generate_new_template(project, genre, series_context, model, client, db)

    episode_label = f"Episode {episode.episode_number}" if episode.episode_number else ""
    # TÁI SỬ DỤNG = string format thuần, KHÔNG gọi LLM lại — đúng yêu cầu "giữ nguyên style, chỉ thay số tập"
    return f"{template.style_prompt}. {template.layout_description}. {episode_label}".strip(". ")


def _generate_new_template(project: Project, genre: str, series_context: str | None, model, client, db: Session) -> ThumbnailTemplate:
    system_prompt = (
        "Bạn là giám đốc nghệ thuật thiết kế thumbnail YouTube cho series phim ngắn. "
        f"Đề xuất 1 style/bố cục thumbnail nhất quán cho series thể loại '{genre}'"
        + (f", bối cảnh: {series_context}" if series_context else "") + ". "
        'Trả lời CHỈ bằng JSON: {"style_prompt": "mô tả phong cách hình ảnh, màu sắc, ánh sáng cho AI '
        'image generator (DALL-E/Midjourney)", "layout_description": "mô tả bố cục, vị trí đặt số tập, '
        'vị trí nhân vật/text"}'
    )
    response = client.chat.completions.create(
        model=model, messages=[{"role": "system", "content": system_prompt}],
        response_format={"type": "json_object"},
    )
    data = json.loads(response.choices[0].message.content)
    template = ThumbnailTemplate(project_id=project.id, style_prompt=data["style_prompt"],
                                  layout_description=data["layout_description"])
    db.add(template)
    db.commit()
    return template
```

### 5. `app/services/export_service.py` — orchestrate cả 3 phần trên, lưu kết quả

```python
def run_export(episode_id: int, config: ExportConfig, job_id: int, db: Session):
    final_path = export_final_video(episode_id, config, job_id, db)
    db.add(AssetFile(episode_id=episode_id, asset_type=AssetType.FINAL_VIDEO, file_path=str(final_path)))

    vi_track = _get_latest_subtitle_track(db, episode_id, language=SubtitleLanguage.VI)
    vi_srt_text = Path(vi_track.file_path).read_text(encoding="utf-8")
    client = get_openrouter_client()
    title, description = generate_title_description(vi_srt_text, config.genre, DEFAULT_CONTENT_MODEL, client)
    thumbnail_prompt = get_or_create_thumbnail_prompt(episode_id, config.genre, config.series_context,
                                                        DEFAULT_CONTENT_MODEL, client, db)

    thumbnail_prompt_path = get_episode_dir(episode_id) / "thumbnail_prompt.txt"
    thumbnail_prompt_path.write_text(thumbnail_prompt, encoding="utf-8")
    db.add(AssetFile(episode_id=episode_id, asset_type=AssetType.THUMBNAIL_PROMPT,
                      file_path=str(thumbnail_prompt_path), metadata_json={"prompt": thumbnail_prompt}))

    final_video_asset = db.query(AssetFile).filter_by(episode_id=episode_id, asset_type=AssetType.FINAL_VIDEO).order_by(AssetFile.id.desc()).first()
    final_video_asset.metadata_json = {**(final_video_asset.metadata_json or {}), "title": title, "description": description}
    db.commit()
```

### 6. API

```
POST /episodes/{id}/export       ExportConfig  -> tạo Job(job_type=EXPORT), enqueue, trả {job_id}
GET  /episodes/{id}/export-result               -> {final_video_path, title, description, thumbnail_prompt}
GET  /episodes/{id}/final-video                  -> stream file FINAL_VIDEO asset (giống GET /episodes/{id}/video
                                                     ở Phase 1/videos.py) — CẦN THÊM, không có trong draft ban đầu:
                                                     `final_video_path` trong ExportResult là đường dẫn filesystem
                                                     server-side, browser không truy cập trực tiếp được, nên nút
                                                     "tải video final" ở FE phải trỏ vào endpoint HTTP này (build
                                                     từ episode_id), không dùng thẳng `final_video_path` làm href.
```

## Frontend

> Xem `docs/frontend-conventions.md` trước — quy ước UI/API-client/testing dùng chung cho mọi Phase. Mục này chỉ mô tả phần riêng của Phase 7.

- **`frontend/src/api/export.ts`** — type `ExportConfig` khớp Pydantic model backend (`video_codec`, `video_bitrate`, `audio_bitrate`, `resolution`, `background_mode`, `genre`, `series_context`) và `ExportResult` (`{final_video_path, title, description, thumbnail_prompt}`); hàm `exportEpisode(episodeId, config)` (POST `.../export` → `{job_id}`), `getExportResult(episodeId)` (GET `.../export-result`).
- Form `ExportConfig`: input cho từng field trên (codec/bitrate = select hoặc text, resolution = select preset, background_mode/genre/series_context = text/textarea).
- Sau khi export xong (`JobProgress` terminal): hiển thị `title`/`description`/`thumbnail_prompt` generate được, cho phép edit trước khi lưu (input/textarea, chưa cần API lưu riêng nếu backend chưa có endpoint update — chỉ hiển thị + cho sửa tại chỗ theo đúng phạm vi API đã plan).
- Nút "Export" gọi `exportEpisode`, theo dõi qua `JobProgress` (tái dùng) — khi terminal, gọi `getExportResult` hiển thị kết quả + link tải video final trỏ vào `${API_BASE_URL}/episodes/{episodeId}/final-video` (KHÔNG dùng thẳng `final_video_path` — xem mục API phía trên).

## Test cần viết

**`tests/unit/test_exporter_asset_selection.py`**
- Chỉ có `RAW_VIDEO` → `pick_best_video_asset` trả `RAW_VIDEO`.
- Có cả `RAW_VIDEO` + `BLURRED_VIDEO` → trả `BLURRED_VIDEO`.
- Có cả 3 → trả `BURNED_VIDEO`.
- Không có asset nào → raise `RuntimeError` rõ ràng.

**`tests/unit/test_content_generator.py`** (mock `client.chat.completions.create`)
- Response JSON hợp lệ → trả đúng `(title, description)`.
- Lần 1 JSON lỗi, lần 2 (retry) hợp lệ → trả đúng, assert gọi API đúng 2 lần.
- Cả 2 lần đều lỗi → raise `ContentGenerationError`.

**`tests/unit/test_thumbnail_template_reuse.py`**
- Tập 1 (project chưa có `ThumbnailTemplate`): mock LLM trả `{"style_prompt": "P", "layout_description": "L"}` → assert `ThumbnailTemplate` được tạo, LLM được gọi **đúng 1 lần**, prompt trả về chứa `"P"`, `"L"`, `"Episode 1"`.
- Tập 2 cùng `project_id` (đã có template từ trên): gọi lại `get_or_create_thumbnail_prompt` → assert LLM **KHÔNG được gọi** (`call_count == 0` tính từ sau bước tạo template), prompt trả về vẫn chứa đúng `"P"`, `"L"` y hệt tập 1, chỉ khác `"Episode 2"`.

**`tests/integration/test_export_e2e.py`** (`@pytest.mark.smoke` — dùng edge-tts thật miễn phí nhưng cần mạng; KHÔNG cần OpenRouter API key cho phần export video, nhưng content/thumbnail generation cần → tách thành 2 test con hoặc mock riêng content generator nếu không muốn tốn phí LLM trong CI)
- Chuẩn bị: clip mẫu vài giây (`testsrc`), `.srt` tiếng Việt mẫu viết tay sẵn (bỏ qua Phase 2/3 thật để không tốn phí) → chạy thật: Phase 4 blur (nếu muốn cover) → Phase 5 burn thật → Phase 6 TTS thật (edge-tts) → Phase 7 export thật (mux + encode).
- Assert: `final_export.mp4` tồn tại, có cả video track và audio track (`probe` kiểm tra), duration khớp gốc trong sai số nhỏ.
- Content/thumbnail generation: mock `client` (không gọi OpenRouter thật trong test này) để tránh phụ thuộc phí — coverage LLM thật đã có ở `test_translate_smoke.py`/unit test JSON validation, không cần lặp lại ở đây.

## Lệnh verify khi xong

```bash
cd backend
./.venv/Scripts/python.exe -m pytest -v
./.venv/Scripts/python.exe -m pytest -v -m smoke
cd ../frontend
npm test -- --run       # toàn bộ vitest FE phải pass
npm run build             # build production, TypeScript strict phải sạch
```

## Definition of Done

- [x] Unit test asset selection + content generator + template reuse pass.
- [x] E2E smoke test render thật pass, file cuối có đủ video+audio.
- [ ] ⚠️ Test tay tạo 2 "tập" cùng series qua API thật → xác nhận thumbnail prompt tập 2 giữ đúng style tập 1, chỉ đổi số tập. **Chưa verify qua API thật** — xem "Vấn đề tồn đọng".
- [x] Frontend: `npm test -- --run` + `npm run build` pass thật; form `ExportConfig` hoạt động, nút Export theo dõi qua `JobProgress`, hiển thị title/description/link tải video final khi xong.
- [x] `CHANGELOG.md` + `docs/README.md` cập nhật.

## Nhật ký triển khai thực tế

_(Cập nhật liên tục trong lúc code — mỗi dòng: ngày + việc đã làm/quyết định đáng chú ý. Không dồn đến cuối Phase mới ghi.)_

- 2026-08-14: Backend hoàn chỉnh — `export/exporter.py` (`pick_best_video_asset` ưu tiên BURNED > BLURRED > RAW, `export_final_video` mux qua `mix_with_background` (Phase 6) nếu có `NARRATION_AUDIO` rồi encode qua `run_ffmpeg` dùng chung Phase 4/5/6), `export/content_generator.py` (`generate_title_description` — LLM JSON retry 2 lần, raise `ContentGenerationError` khi vẫn lỗi), `export/thumbnail_prompt_generator.py` (`get_or_create_thumbnail_prompt` — query `ThumbnailTemplate` theo `project_id`, tạo mới qua LLM chỉ khi chưa có, format lại `style_prompt + layout_description + "Episode N"` khi tái sử dụng — KHÔNG gọi LLM lần 2).
- 2026-08-14: `services/export_service.py` (ban đầu tạo nhầm dưới `app/export/`, tự phát hiện qua đối chiếu lại "Cấu trúc file cần tạo" của doc này và di chuyển đúng sang `app/services/` trước khi chạy test nào) — orchestrate: mux+encode → lưu `AssetFile(FINAL_VIDEO)` → đọc `SubtitleTrack` VI mới nhất → gọi content_generator + thumbnail_prompt_generator → lưu `AssetFile(THUMBNAIL_PROMPT)` + gắn `title`/`description` vào `metadata_json` của `FINAL_VIDEO`. Luôn bắt exception và set `JobStatus.FAILED` (dùng lại pattern `_fail()` từ `tts_service.py`), không để job kẹt RUNNING.
- 2026-08-14: `tasks/export_tasks.py` + `api/export.py` (`POST /episodes/{id}/export`, `GET /episodes/{id}/export-result`, `GET /episodes/{id}/final-video` — endpoint stream file cuối, thêm ngoài draft gốc của doc vì `final_video_path` là đường dẫn filesystem server-side, FE cần 1 endpoint HTTP để tải). Đăng ký router trong `main.py` + `app.tasks.export_tasks` vào `celery_app.py` `include=[...]`. Xác nhận qua đọc `api/jobs.py`: `EXPORT` KHÔNG thêm vào `JOB_TYPE_TASKS` (dict retry chung) — giống `TRANSLATE`/`SUBTITLE_BURN`/`TTS`, vì task cần thêm `config` (ExportConfig) không tái tạo được chỉ từ `episode_id`+`job_id`.
- 2026-08-14: 9 unit test mới (`test_exporter_asset_selection.py` 4 test, `test_content_generator.py` 3 test, `test_thumbnail_template_reuse.py` 2 test) — pass ngay lần chạy đầu.
- 2026-08-14: `tests/integration/test_export_e2e.py` (`@pytest.mark.smoke`) — pipeline thật: `testsrc`+`anullsrc` làm video giả lập, edge-tts thật qua `sync_line()`+`build_narration_track()` cho 12 dòng `tts_sample_vi.srt`, LLM mock (tránh tốn phí — coverage LLM thật đã có ở `test_translate_smoke.py`/unit test JSON validation). Cố tình bỏ qua Phase 4/5 thật (dùng RAW_VIDEO trực tiếp) — đã có smoke test riêng cho blur/burn, tránh lặp lại test đã có ở Phase khác. Viết thêm helper `_has_stream()` cục bộ trong test (ffprobe check video/audio stream) vì `app/core/media_probe.py` chưa có sẵn hàm này — không sửa module dùng chung cho nhu cầu chỉ dùng trong 1 test. Pass lần chạy đầu, 28.51s.
- 2026-08-14: Full backend suite sau Phase 7: **108 passed, 8 deselected** (từ baseline 99 passed/7 deselected của Phase 6).
- 2026-08-14: Frontend — `api/export.ts` (type `ExportConfig` khớp Pydantic, **có thêm field `model: string`** so với draft gốc của mục Frontend trong doc này, vì backend `ExportConfig` đã chốt field `model` bắt buộc từ trước — xem mục "Sai khác so với draft ban đầu" phía trên), `export/ExportPanel.tsx` (form resolution/background_mode/genre/series_context, nút Export qua `JobProgress` tái dùng, khi terminal gọi `getExportResult` hiển thị title/description/thumbnail_prompt editable tại chỗ (chưa có API lưu riêng, đúng phạm vi plan) + link tải `${API_BASE_URL}/episodes/{id}/final-video`), wire vào `ProjectDetailPage` ngay sau `TtsPanel` (gate `status === 'ready'`). 5 test mới trong `ExportPanel.test.tsx`. Tổng **21 test file, 80 passed**, `npm run build` sạch (TypeScript strict).

## Vấn đề tồn đọng / Sai khác so với plan

_(Bug chưa fix, thiếu fixture/dependency cần tự chuẩn bị, giả định chưa xác nhận (đánh dấu ⚠️ GIẢ ĐỊNH), rủi ro phát hiện thêm ngoài dự kiến, đề xuất cho Phase sau.)_

- ⚠️ **Test tay tạo 2 "tập" cùng series qua API thật (mục DoD) chưa verify được** — cần chạy real FastAPI + Celery worker + Redis + gọi thật `POST /episodes/{id}/export` cho 2 episode cùng project, tốn phí LLM thật qua OpenRouter (key thật đã có sẵn ở `backend/.env`). Được hỏi trực tiếp trong session này, người dùng chọn **bỏ qua, ghi tồn đọng** thay vì chạy ngay — vì logic `get_or_create_thumbnail_prompt` (tạo mới tập 1, tái sử dụng không gọi LLM tập 2, giữ đúng style) đã được unit test `test_thumbnail_template_reuse.py` cover đầy đủ (mock LLM) và luồng export end-to-end thật đã cover ở `test_export_e2e.py` (dùng LLM mock). Nếu người dùng muốn xác nhận qua API thật sau này: cần `docker compose up redis`, chạy `celery -A app.core.celery_app worker --pool=solo` (Windows, xem `docs/phase-0-setup.md`), chạy backend, tạo 2 episode cùng 1 project, gọi export cho từng episode, so sánh `thumbnail_prompt` trả về ở `GET /episodes/{id}/export-result`.
