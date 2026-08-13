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
```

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
POST /episodes/{id}/export   ExportConfig  -> tạo Job(job_type=EXPORT), enqueue, trả {job_id}
GET  /episodes/{id}/export-result           -> {final_video_path, title, description, thumbnail_prompt}
```

## Frontend

> Xem `docs/frontend-conventions.md` trước — quy ước UI/API-client/testing dùng chung cho mọi Phase. Mục này chỉ mô tả phần riêng của Phase 7.

- **`frontend/src/api/export.ts`** — type `ExportConfig` khớp Pydantic model backend (`video_codec`, `video_bitrate`, `audio_bitrate`, `resolution`, `background_mode`, `genre`, `series_context`) và `ExportResult` (`{final_video_path, title, description, thumbnail_prompt}`); hàm `exportEpisode(episodeId, config)` (POST `.../export` → `{job_id}`), `getExportResult(episodeId)` (GET `.../export-result`).
- Form `ExportConfig`: input cho từng field trên (codec/bitrate = select hoặc text, resolution = select preset, background_mode/genre/series_context = text/textarea).
- Sau khi export xong (`JobProgress` terminal): hiển thị `title`/`description`/`thumbnail_prompt` generate được, cho phép edit trước khi lưu (input/textarea, chưa cần API lưu riêng nếu backend chưa có endpoint update — chỉ hiển thị + cho sửa tại chỗ theo đúng phạm vi API đã plan).
- Nút "Export" gọi `exportEpisode`, theo dõi qua `JobProgress` (tái dùng) — khi terminal, gọi `getExportResult` hiển thị kết quả + link tải video final (`<a href={final_video_path} download>`).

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

- [ ] Unit test asset selection + content generator + template reuse pass.
- [ ] E2E smoke test render thật pass, file cuối có đủ video+audio.
- [ ] Test tay tạo 2 "tập" cùng series qua API thật → xác nhận thumbnail prompt tập 2 giữ đúng style tập 1, chỉ đổi số tập.
- [ ] Frontend: `npm test -- --run` + `npm run build` pass thật; form `ExportConfig` hoạt động, nút Export theo dõi qua `JobProgress`, hiển thị title/description/link tải video final khi xong.
- [ ] `CHANGELOG.md` + `docs/README.md` cập nhật.

## Nhật ký triển khai thực tế

_(Cập nhật liên tục trong lúc code — mỗi dòng: ngày + việc đã làm/quyết định đáng chú ý. Không dồn đến cuối Phase mới ghi.)_

- (chưa có)

## Vấn đề tồn đọng / Sai khác so với plan

_(Bug chưa fix, thiếu fixture/dependency cần tự chuẩn bị, giả định chưa xác nhận (đánh dấu ⚠️ GIẢ ĐỊNH), rủi ro phát hiện thêm ngoài dự kiến, đề xuất cho Phase sau.)_

- (chưa có)
