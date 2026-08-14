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
⚠️ Chỉ backslash-escape `:` là **chưa đủ** khi build chuỗi `-vf` — xem mục "Nhật ký triển khai thực tế" 2026-08-14 (bug filterchain parse) để biết vì sao phải bọc thêm dấu nháy đơn `'...'` quanh mỗi giá trị path tại nơi ghép chuỗi `-vf` (không sửa trong hàm này).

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
        ["-i", str(raw_video.file_path), "-vf", f"ass=filename='{ass_escaped}':fontsdir='{fonts_dir}'",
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

- [x] Unit test `.ass` style parse lại khớp 100% với config đã truyền cho ≥3 bộ config khác nhau.
- [x] Integration test render thật pass — **3 passed thật** (font bundle đã có + bug filterchain parse đã fix, xem nhật ký 2026-08-14).
- [x] Test tay: burn 1 video thật có subtitle tiếng Việt đủ dấu (ă, â, ê, ô, ơ, ư, đ...) → xem bằng mắt trong video output, không bị lỗi ô vuông/mất dấu — **đã làm, xác nhận PASS qua Read tool xem ảnh frame extract từ video output thật**.
- [x] Frontend: `npm test -- --run` + `npm run build` pass thật; form style + preview tĩnh hoạt động đúng, nút Burn theo dõi qua `JobProgress`.
- [x] `CHANGELOG.md` + `docs/README.md` cập nhật.

## Nhật ký triển khai thực tế

_(Cập nhật liên tục trong lúc code — mỗi dòng: ngày + việc đã làm/quyết định đáng chú ý. Không dồn đến cuối Phase mới ghi.)_

- 2026-08-14: Cài `pysubs2==1.7.3` vào `backend/.venv` qua proxy công ty (`--trusted-host pypi.org --trusted-host files.pythonhosted.org`), thêm vào `requirements.txt` sau `numpy`.
- 2026-08-14: Implement xong toàn bộ backend (`subtitle_style.py`, `word_wrap.py`, `path_escape.py`, `ass_converter.py`, `subtitle_burn_service.py`, `subtitle_burn_tasks.py`, `api/subtitle_burn.py`) đúng theo pseudocode trong doc, wire vào `main.py` + `celery_app.py` (task phải nằm trong `include=[...]` — bài học từ Phase 4).
- 2026-08-14: **Sai khác so với plan** — `ALIGNMENT_MAP` trong plan dùng plain int (`{"bottom": 2, "top": 8, "middle": 5}`), nhưng gán `style.alignment` bằng plain int khiến `pysubs2` bắn `DeprecationWarning` ("should be an Alignment instance"). Kiểm tra trực tiếp API `pysubs2.Alignment` (enum: `BOTTOM_CENTER=2`, `MIDDLE_CENTER=5`, `TOP_CENTER=8`, khớp giá trị plan) → đổi `ALIGNMENT_MAP` sang dùng `pysubs2.Alignment.BOTTOM_CENTER`/`.TOP_CENTER`/`.MIDDLE_CENTER`. Đã cập nhật code thật (`app/subtitle/ass_converter.py`); plan pseudocode ở trên vẫn giữ nguyên plain-int cho dễ đọc nhưng ghi rõ deviation ở đây theo quy tắc #2 CLAUDE.md.
- 2026-08-14: Viết xong `test_word_wrap.py` (3 test), `test_ass_converter.py` (parametrize 3 config + 2 test riêng cho PlayRes/warning count), `test_subtitle_burn_render.py` (parametrize 3 config, `skipif` khi thiếu font). Text mẫu trong `test_long_text_wraps_into_exactly_two_lines_without_cutting_words` phải chọn tay để khớp đúng 2 dòng ≤20 ký tự với thuật toán greedy wrap (câu đầu tiên thử ra 3 dòng thay vì 2 → đổi câu).
- 2026-08-14: `cd backend && ./.venv/Scripts/python.exe -m pytest -v` → **81 passed, 3 skipped, 5 deselected** (baseline trước Phase 5 là 73 passed/5 deselected — không có regression). 3 test skip vì thiếu `backend/assets/fonts/NotoSans-Regular.ttf` (đúng theo thiết kế — xem mục Vấn đề tồn đọng).
- 2026-08-14: Implement frontend: `api/subtitleBurn.ts` (type `SubtitleStyleConfig` khớp Pydantic, `DEFAULT_SUBTITLE_STYLE`, hàm `burnSubtitle`), `subtitle/SubtitleStylePreview.tsx` (preview tĩnh dùng CSS `text-stroke`/background xấp xỉ style thật, không gọi API — theo đúng pattern `BlurPreviewOverlay`), `subtitle/SubtitleBurnPanel.tsx` (form đầy đủ field của `SubtitleStyleConfig` + nút Burn + `JobProgress` tái sử dụng), wire vào `ProjectDetailPage.tsx` ngay sau `BlurEditor` trong nhánh `episode.status === 'ready'`. Panel tự ẩn (`return null`) khi episode chưa có subtitle track `vi`.
- 2026-08-14: Viết test `api/subtitleBurn.test.ts`, `subtitle/SubtitleStylePreview.test.tsx`, `subtitle/SubtitleBurnPanel.test.tsx` (không có vi track → ẩn panel; burn với style mặc định → gọi đúng payload + hiện `JobProgress`; đổi style form → payload cập nhật đúng; lỗi API → hiện `Alert`).
- 2026-08-14: `npm test -- --run` → **68 passed (18 test files)**, không regression. `npm run build` → `tsc -b && vite build` sạch, build production thành công (chỉ có warning chunk-size >500kB đã tồn tại từ trước, không liên quan Phase 5).
- 2026-08-14: Người dùng cung cấp font (`C:\Users\ADMIN\Downloads\Noto_Sans.zip`) → giải nén `static/NotoSans-Regular.ttf` (629024 bytes) vào `backend/assets/fonts/NotoSans-Regular.ttf`. Chạy lại `test_subtitle_burn_render.py` lần đầu với font thật (trước đó luôn skip) → **cả 3 test FAIL** (không phải skip) với lỗi ffmpeg thật: `[AVFilterGraph] No option name near '...sample.ass:fontsdir=C:/...'`, `Error parsing filterchain 'ass=filename=C\:/.../sample.ass:fontsdir=C\:/.../fonts'`.
- 2026-08-14: **Bug thật phát hiện lần đầu khi ffmpeg thật sự chạy `ass` filter** (trước đó luôn bị `pytest.skip` che mất, chưa từng chạy thật). Root cause: chỉ backslash-escape dấu `:` trong path (`C\:/...`) là **không đủ** để ffmpeg filtergraph parser (libavfilter) phân tách đúng 2 option `filename=...:fontsdir=...` khi cả 2 giá trị đều chứa ký tự `:` đã escape — parser bị lẫn lộn ranh giới giữa 2 option. Đã reproduce trực tiếp bằng script gọi `subprocess.run` y hệt code thật (loại trừ khả năng do Git Bash/MSYS mangle argv) → xác nhận lỗi xảy ra kể cả khi gọi thẳng từ Python, không phải do lớp shell nào khác. Fix: bọc thêm dấu nháy đơn quanh mỗi giá trị đã escape: `ass=filename='C\:/...':fontsdir='C\:/...'` (giữ nguyên backslash-escape bên trong, nháy đơn báo cho parser biết ranh giới giá trị) → test PASS ngay. Đã sửa `app/services/subtitle_burn_service.py` (dòng build `-vf`) và `tests/integration/test_subtitle_burn_render.py` (test tự build `-vf` riêng, không gọi qua service, nên phải sửa cả 2 nơi). `app/subtitle/path_escape.py` giữ nguyên không đổi — vấn đề nằm ở nơi ghép chuỗi `-vf`, không phải ở hàm escape.
- 2026-08-14: `pytest tests/integration/test_subtitle_burn_render.py -v` → **3 passed** (thật, không skip). Full suite: `84 passed, 5 deselected` (trước đó 81 passed/3 skipped/5 deselected — 3 test skip trước đây giờ chạy thật và pass, không regression).
- 2026-08-14: Test tay burn video thật với 2 dòng phụ đề tiếng Việt đủ dấu (`Xin chào các bạn, hôm nay trời đẹp quá` / `Ăn ở đầy đủ, ương ngạnh, ơn nghĩa, ưu tiên, đủng đỉnh` — cố tình chọn câu phủ hầu hết nguyên âm có dấu: ă, â, ê, ô, ơ, ư, đ, và các dấu thanh ạ/ữ/ơn/ỉnh), style `background_box=True`. Extract frame bằng ffmpeg tại 2 mốc thời gian, xem trực tiếp bằng mắt qua Read tool (ảnh PNG) → **chữ hiển thị đúng 100%, không mất dấu, không ô vuông/tofu, background box + vị trí bottom đúng như config**. Xoá toàn bộ script/file tạm sau khi xong (`_manual_burn_test.py`, `_manual_burn_tmp/`).

## Vấn đề tồn đọng / Sai khác so với plan

_(Bug chưa fix, thiếu fixture/dependency cần tự chuẩn bị, giả định chưa xác nhận (đánh dấu ⚠️ GIẢ ĐỊNH), rủi ro phát hiện thêm ngoài dự kiến, đề xuất cho Phase sau.)_

- ✅ **Đã giải quyết** — Thiếu font bundle: người dùng cung cấp `Noto_Sans.zip` (2026-08-14), đã giải nén `NotoSans-Regular.ttf` vào đúng đường dẫn.
- ✅ **Đã giải quyết** — Bug ffmpeg filterchain parse (`No option name near ...`) phát hiện ngay khi font có thật và integration test chạy thật lần đầu: chỉ backslash-escape `:` trong path là không đủ khi ghép 2 option `filename=...:fontsdir=...` trong cùng chuỗi `-vf`; phải bọc thêm dấu nháy đơn quanh mỗi giá trị (`ass=filename='C\:/...':fontsdir='C\:/...'`). Đã sửa `subtitle_burn_service.py` + test file. Chi tiết root cause/cách reproduce: xem nhật ký 2026-08-14. **Đây là sai khác thật so với plan gốc** (pseudocode trong mục "5. `app/services/subtitle_burn_service.py`" ở trên đã cập nhật khớp code thật).
- ✅ **Đã giải quyết** — Test tay burn video thật với phụ đề tiếng Việt đủ dấu: PASS, xem chi tiết nhật ký 2026-08-14.
- ⚠️ GIẢ ĐỊNH — CẦN XÁC NHẬN: `ALIGNMENT_MAP` đổi từ plain int (plan) sang `pysubs2.Alignment` enum (lý do: tránh `DeprecationWarning`, xem nhật ký 2026-08-14 ở trên) — hành vi/giá trị số không đổi, chỉ đổi kiểu dữ liệu Python nội bộ, không ảnh hưởng output `.ass`/UX.
- Toàn bộ Definition of Done đã tick đủ, có bằng chứng thật (pytest/npm log + xem ảnh frame extract thật). Phase 5 coi như **Done hoàn toàn**.
