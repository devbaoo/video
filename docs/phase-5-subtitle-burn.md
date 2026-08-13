# Phase 5 — Burn Vietsub vào video

## Verify trước khi bắt đầu

```bash
cd backend && ./.venv/Scripts/python.exe -m pytest -v
```

## Mục tiêu

Đọc `.srt` tiếng Việt (từ Phase 3), style hóa qua `.ass` (`pysubs2`), burn vào video bằng ffmpeg, tùy chỉnh vị trí/font/cỡ/màu/viền/nền/căn lề, tự xuống dòng không tràn khung hình.

## Cài thêm dependency

```
pysubs2==1.7.3
```

## ⚠️ Chuẩn bị font — bắt buộc trước khi test render thật

Tôi (Claude) không thể tạo file font thật. **Trước khi chạy integration test của Phase này**, tự tải 1 font Unicode đầy đủ tiếng Việt có dấu (khuyến nghị [Noto Sans](https://fonts.google.com/noto/specimen/Noto+Sans) hoặc Be Vietnam Pro), đặt vào `backend/assets/fonts/NotoSans-Regular.ttf`. Đường dẫn này sẽ được dùng làm `fontsdir` cho ffmpeg `ass` filter — **không phụ thuộc font đã cài sẵn trên hệ điều hành** (tránh lỗi thiếu dấu tiếng Việt khi mang app sang máy khác, đúng rủi ro đã ghi trong `PLAN.md` Phase 5/8).

## Settings mới

```python
subtitle_fonts_dir: str = "./assets/fonts"
subtitle_default_font: str = "Noto Sans"
```

## Cấu trúc file cần tạo

```
backend/app/
  subtitle/
    __init__.py
    ass_converter.py         # SrtToAssConverter — style hóa theo config
    word_wrap.py               # wrap_text(text, max_chars_per_line) -> str với \N
    path_escape.py               # escape_ffmpeg_filter_path(path) -> str (Windows-safe)
  services/
    subtitle_burn_service.py
  tasks/
    subtitle_burn_tasks.py
  api/
    subtitle_burn.py             # POST /episodes/{id}/subtitle-burn
  schemas/
    subtitle_style.py               # SubtitleStyleConfig (pydantic)

backend/tests/unit/
  test_word_wrap.py
  test_ass_converter.py           # style config -> parse lại .ass, so khớp field
backend/tests/integration/
  test_subtitle_burn_render.py    # render thật với ≥3 config khác nhau
```

## Chi tiết implementation

### 1. `app/schemas/subtitle_style.py`

```python
class SubtitleStyleConfig(BaseModel):
    position: Literal["top", "bottom", "middle"] = "bottom"
    font_family: str = "Noto Sans"
    font_size: int = 42
    primary_color_hex: str = "#FFFFFF"
    outline_color_hex: str = "#000000"
    outline_width: float = 2.0
    background_box: bool = False
    background_color_hex: str = "#000000"
    background_opacity: float = 0.5   # 0-1, chỉ áp dụng khi background_box=True
    margin_horizontal: int = 40
    margin_vertical: int = 60
    max_chars_per_line: int = 34
    max_lines: int = 2
```

### 2. `app/subtitle/word_wrap.py`

```python
@dataclass
class WrapResult:
    text_with_breaks: str    # dùng "\N" (ASS newline literal, KHÔNG phải "\n")
    line_count: int
    exceeded_max_lines: bool

def wrap_text(text: str, max_chars_per_line: int, max_lines: int) -> WrapResult:
    words = text.split()
    lines: list[str] = []
    current = ""
    for w in words:
        candidate = f"{current} {w}".strip()
        if len(candidate) > max_chars_per_line and current:
            lines.append(current)
            current = w
        else:
            current = candidate
    if current:
        lines.append(current)
    return WrapResult("\\N".join(lines), len(lines), len(lines) > max_lines)
```
Dòng nào `exceeded_max_lines=True` → service **không cắt bớt nội dung**, chỉ gom lại thành danh sách cảnh báo trả về qua `Job` (giống cơ chế `sync_warning` ở Phase 6) để người dùng tự review/rút gọn bản dịch nếu muốn.

### 3. `app/subtitle/path_escape.py` — Windows ffmpeg filter path escaping (lỗi rất hay gặp)

```python
def escape_ffmpeg_filter_path(path: Path) -> str:
    """ffmpeg filter option (vd `ass=filename=...`) coi ':' là ký tự phân tách option
    -> ổ đĩa Windows kiểu 'C:' PHẢI escape thành 'C\\:'. Backslash cũng phải đổi thành '/'."""
    p = str(path.resolve()).replace("\\", "/")
    return p.replace(":", "\\:")
```

### 4. `app/subtitle/ass_converter.py`

```python
ALIGNMENT_MAP = {"bottom": 2, "top": 8, "middle": 5}   # ASS numpad alignment

class SrtToAssConverter:
    def convert(self, srt_path: Path, config: SubtitleStyleConfig, video_width: int, video_height: int) -> tuple[Path, list[str]]:
        """Trả về (đường dẫn .ass, list cảnh báo dòng-quá-dài)."""
        import pysubs2
        subs = pysubs2.load(str(srt_path), encoding="utf-8")
        subs.info["PlayResX"] = str(video_width)     # BẮT BUỘC khớp resolution video thật,
        subs.info["PlayResY"] = str(video_height)     # nếu không vị trí/cỡ chữ sẽ sai tỉ lệ khi render

        style = pysubs2.SSAStyle()
        style.fontname = config.font_family
        style.fontsize = config.font_size
        style.primarycolor = _hex_to_ass_color(config.primary_color_hex)
        style.outlinecolor = _hex_to_ass_color(config.outline_color_hex)
        style.outline = config.outline_width
        style.shadow = 0
        style.alignment = ALIGNMENT_MAP[config.position]
        style.marginl = style.marginr = config.margin_horizontal
        style.marginv = config.margin_vertical
        if config.background_box:
            style.borderstyle = 3   # opaque box thay vì outline mỏng
            style.backcolor = _hex_to_ass_color(config.background_color_hex, alpha=config.background_opacity)
        subs.styles["Default"] = style

        warnings = []
        for line in subs:
            line.style = "Default"
            wrapped = wrap_text(line.plaintext, config.max_chars_per_line, config.max_lines)
            line.text = wrapped.text_with_breaks
            if wrapped.exceeded_max_lines:
                warnings.append(f"Dòng tại {line.start}ms vượt {config.max_lines} dòng sau khi wrap")

        ass_path = srt_path.with_suffix(".ass")
        subs.save(str(ass_path))
        return ass_path, warnings
```
`_hex_to_ass_color`: parse `"#RRGGBB"` → `pysubs2.Color(r, g, b, a=int((1-alpha)*255))` (ASS alpha ngược: 0=đục hoàn toàn, 255=trong suốt hoàn toàn — chú ý dễ lộn ngược dấu).

### 5. `app/services/subtitle_burn_service.py`

```python
def burn_subtitle(episode_id: int, vi_track_id: int, style: SubtitleStyleConfig, job_id: int, db: Session):
    episode = db.get(Episode, episode_id)
    track = db.get(SubtitleTrack, vi_track_id)   # phải language=VI
    raw_video = _get_raw_video_asset(db, episode_id)
    metadata = probe_video_metadata(Path(raw_video.file_path))   # tái dùng từ Phase 1

    ass_path, warnings = SrtToAssConverter().convert(Path(track.file_path), style, metadata.width, metadata.height)

    fonts_dir = escape_ffmpeg_filter_path(Path(get_settings().subtitle_fonts_dir))
    ass_escaped = escape_ffmpeg_filter_path(ass_path)
    out_path = get_episode_dir(episode_id) / "burned_video.mp4"

    run_ffmpeg(
        ["-i", str(raw_video.file_path), "-vf", f"ass=filename={ass_escaped}:fontsdir={fonts_dir}",
         "-c:a", "copy", str(out_path)],
        total_duration_seconds=metadata.duration_seconds,
        on_progress=lambda p: _update_job_progress(db, job_id, p),
    )

    db.add(AssetFile(episode_id=episode_id, asset_type=AssetType.BURNED_VIDEO, file_path=str(out_path),
                      metadata_json={"style_warnings": warnings}))
    # Job.status = SUCCESS, kể cả khi có warnings (không phải lỗi cứng)
```

### 6. API

```
POST /episodes/{id}/subtitle-burn   {vi_track_id: int, style: SubtitleStyleConfig}
                                     -> tạo Job(job_type=SUBTITLE_BURN), enqueue, trả {job_id}
```

## Frontend

> Xem `docs/frontend-conventions.md` trước — quy ước UI/API-client/testing dùng chung cho mọi Phase. Mục này chỉ mô tả phần riêng của Phase 5.

- **`frontend/src/api/subtitleBurn.ts`** — type `SubtitleStyleConfig` khớp chính xác Pydantic model backend (`position`, `font_family`, `font_size`, `primary_color_hex`, `outline_color_hex`, `outline_width`, `background_box`, `background_color_hex`, `background_opacity`, `margin_horizontal`, `margin_vertical`, `max_chars_per_line`, `max_lines`); hàm `burnSubtitle(episodeId, {vi_track_id, style})` (POST `.../subtitle-burn` → `{job_id}`).
- Form cấu hình style: input cho từng field trên (vị trí = select top/bottom/middle, font = select/text, size = number, màu = `<input type="color">`, viền/nền = tương tự + toggle background box, margin = number).
- Preview live ở mức đơn giản: 1 `<canvas>` hoặc `<div>` overlay text tĩnh mô phỏng vị trí/font/màu/nền theo style đang chọn (không bắt buộc render video thật — chỉ để người dùng hình dung trước khi burn thật) — cập nhật theo state form realtime, không gọi API.
- Nút "Burn" gọi `burnSubtitle`, theo dõi qua `JobProgress` (tái dùng) — khi terminal, invalidate query episode để hiển thị asset file kết quả.

## Test cần viết

**`tests/unit/test_word_wrap.py`**
- Câu ngắn (< max_chars) → 1 dòng, không `\N`.
- Câu dài vừa đủ 2 dòng → đúng 2 dòng, không cắt từ giữa từ (luôn wrap tại khoảng trắng).
- Câu rất dài vượt `max_lines * max_chars_per_line` → `exceeded_max_lines=True`, nội dung KHÔNG bị mất chữ nào (assert nối lại tất cả dòng == text gốc sau khi bỏ `\N`).

**`tests/unit/test_ass_converter.py`** (không cần ffmpeg, chỉ cần `pysubs2`)
- Convert 1 file `.srt` mẫu với 3 bộ `SubtitleStyleConfig` khác nhau (top/bottom/middle, font khác nhau, có/không background box) → **parse lại `.ass` bằng `pysubs2.load`**, assert `style.fontname`, `style.fontsize`, `style.alignment`, `style.marginv` khớp đúng config đã truyền.
- `PlayResX`/`PlayResY` trong `.ass` khớp đúng `video_width`/`video_height` truyền vào.
- Case `background_box=True` → assert `style.borderstyle == 3`.

**`tests/integration/test_subtitle_burn_render.py`**
- Clip mẫu ~5s (`ffmpeg -f lavfi testsrc`, tạo trong test qua `tmp_path`, không cần fixture có sẵn) + `.srt` mẫu 2-3 dòng.
- Render với ≥3 config khác nhau (top/bottom, font khác nhau) → mỗi lần assert: output tồn tại, `probe_video_metadata(output).duration_seconds` xấp xỉ input (sai số < 0.5s), ffprobe không lỗi.
- `pytest.skip` rõ ràng nếu `backend/assets/fonts/NotoSans-Regular.ttf` chưa có (dùng `Path(...).exists()`).

## Lệnh verify khi xong

```bash
cd backend
./.venv/Scripts/python.exe -m pytest -v
cd ../frontend
npm test -- --run       # toàn bộ vitest FE phải pass
npm run build             # build production, TypeScript strict phải sạch
```

## Definition of Done

- [ ] Unit test `.ass` style parse lại khớp 100% với config đã truyền cho ≥3 bộ config khác nhau.
- [ ] Integration test render thật pass (yêu cầu đã có font bundle).
- [ ] Test tay: burn 1 video thật có subtitle tiếng Việt đủ dấu (ă, â, ê, ô, ơ, ư, đ...) → xem bằng mắt trong video output, không bị lỗi ô vuông/mất dấu.
- [ ] Frontend: `npm test -- --run` + `npm run build` pass thật; form style + preview tĩnh hoạt động đúng, nút Burn theo dõi qua `JobProgress`.
- [ ] `CHANGELOG.md` + `docs/README.md` cập nhật.

## Nhật ký triển khai thực tế

_(Cập nhật liên tục trong lúc code — mỗi dòng: ngày + việc đã làm/quyết định đáng chú ý. Không dồn đến cuối Phase mới ghi.)_

- (chưa có)

## Vấn đề tồn đọng / Sai khác so với plan

_(Bug chưa fix, thiếu fixture/dependency cần tự chuẩn bị, giả định chưa xác nhận (đánh dấu ⚠️ GIẢ ĐỊNH), rủi ro phát hiện thêm ngoài dự kiến, đề xuất cho Phase sau.)_

- (chưa có)
