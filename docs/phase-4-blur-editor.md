# Phase 4 — Video Editor: hiệu ứng Blur

## Verify trước khi bắt đầu

```bash
cd backend && ./.venv/Scripts/python.exe -m pytest -v
cd frontend && npm test && npm run build
```

## Mục tiêu

Chọn vùng + khoảng thời gian cần blur trên canvas, nhiều vùng độc lập, mỗi vùng có keyframe di chuyển (nội suy tuyến tính), render ra video qua ffmpeg.

## ⚠️ Quyết định kỹ thuật quan trọng — đọc trước khi code

1. **Blur chỉ active trong khoảng `[keyframe đầu.timestamp, keyframe cuối.timestamp]` của mỗi vùng** — ngoài khoảng đó KHÔNG áp blur (không phải "áp toàn video"). Trong khoảng active, vị trí tại các mốc thời gian ngoài dải (về lý thuyết không xảy ra vì active range = đúng dải keyframe) được **clamp** về giá trị keyframe gần nhất.
2. **Kích thước box (w/h) KHÔNG animate theo thời gian trong bản MVP** — giữ cố định theo keyframe đầu tiên của vùng đó. Lý do: ffmpeg `crop` filter với `w`/`h` dạng expression đổi theo `t` có giới hạn kỹ thuật thật (output frame size động dễ vỡ pipeline blur→overlay). Người dùng vẫn **di chuyển** (x/y) được theo thời gian, chỉ không **resize động**. Nếu khách hàng yêu cầu resize động thật, đây là điểm cần đánh giá lại riêng (có thể chuyển sang chiến lược "render theo segment rồi concat" đã ghi trong `PLAN.md`).
3. Filter graph build **động theo số lượng vùng blur** — xem `blur_filter_builder.py` bên dưới, đây là phần khó nhất của Phase.

## Data model — cần ALTER bảng `blur_regions` (đã tạo từ Phase 0, thiếu 2 cột)

Sửa `app/models/blur_region.py`, thêm:
```python
start_time_seconds: Mapped[float] = mapped_column(Float, nullable=False)
end_time_seconds: Mapped[float] = mapped_column(Float, nullable=False)
```
(Giữ nguyên `keyframes_json`.) Generate + chạy migration:
```bash
cd backend
./.venv/Scripts/python.exe -m alembic revision --autogenerate -m "add start/end time to blur_regions"
./.venv/Scripts/python.exe -m alembic upgrade head
```
**Ràng buộc validate ở API layer** (không phải DB constraint): `start_time_seconds == min(kf.timestamp)`, `end_time_seconds == max(kf.timestamp)` của chính `keyframes_json` đó — tính tự động từ keyframes khi lưu, không để client tự gửi lệch.

## Cấu trúc file cần tạo

```
backend/app/
  video/
    __init__.py
    keyframe.py                 # interpolate_region(keyframes, t) -> BoxRegion | None (clamp 2 đầu)
    blur_filter_builder.py        # build_blur_filter_complex(regions, blur_strength=20) -> str
    ffmpeg_runner.py                # run_ffmpeg(args, on_progress) — DÙNG CHUNG cho Phase 4/5/6/7
    frame_extractor.py               # extract_frame_jpeg(video_path, timestamp) -> bytes
  services/
    blur_render_service.py
  tasks/
    blur_tasks.py
  api/
    blur_regions.py                    # CRUD BlurRegion + POST render
    frames.py                           # GET /episodes/{id}/frame?timestamp=

backend/tests/unit/
  test_keyframe_interpolation.py
  test_blur_filter_builder.py
  test_ffmpeg_progress_parsing.py       # tái dùng pattern giống runner Phase 1 nhưng cho ffmpeg (`frame=`, `time=`)

backend/tests/integration/
  test_blur_render.py                    # render clip mẫu ngắn thật, so sánh độ mờ giữa các frame

frontend/src/editor/
  BlurCanvas.tsx                          # fabric.js canvas vẽ/kéo/resize rectangle
  Timeline.tsx                             # scrub thời gian, thêm/xoá keyframe tại thời điểm hiện tại
  useBlurRegions.ts                         # state hook (local) + save qua API
frontend/src/api/blurRegions.ts
frontend/src/editor/BlurCanvas.test.tsx      # vitest: thêm rectangle -> state cập nhật đúng toạ độ
frontend/src/editor/useBlurRegions.test.ts     # vitest: add/remove keyframe logic
```

## Chi tiết implementation

### 1. `app/video/keyframe.py`

```python
@dataclass
class BoxRegion:
    x: float; y: float; w: float; h: float

def interpolate_region(keyframes: list[dict], t: float) -> BoxRegion | None:
    if not keyframes:
        return None
    kfs = sorted(keyframes, key=lambda k: k["timestamp"])
    if t <= kfs[0]["timestamp"]:
        k = kfs[0]; return BoxRegion(k["x"], k["y"], k["w"], k["h"])
    if t >= kfs[-1]["timestamp"]:
        k = kfs[-1]; return BoxRegion(k["x"], k["y"], k["w"], k["h"])
    for a, b in zip(kfs, kfs[1:]):
        if a["timestamp"] <= t <= b["timestamp"]:
            ratio = (t - a["timestamp"]) / (b["timestamp"] - a["timestamp"])
            return BoxRegion(
                x=a["x"] + (b["x"] - a["x"]) * ratio,
                y=a["y"] + (b["y"] - a["y"]) * ratio,
                w=a["w"],  # w/h KHÔNG nội suy — xem lưu ý kỹ thuật #2 ở đầu file
                h=a["h"],
            )
    raise AssertionError("unreachable — kfs đã sort và t đã check trong range")
```

### 2. `app/video/blur_filter_builder.py` — phần khó nhất

```python
def _piecewise_expr(keyframes: list[dict], field: str) -> str:
    """Sinh biểu thức ffmpeg dạng nested if(lt(t,T), value, ...) cho nội suy tuyến tính, clamp 2 đầu.
    field chỉ dùng cho 'x' hoặc 'y' (w/h lấy cố định từ keyframe đầu — xem lưu ý #2)."""
    kfs = sorted(keyframes, key=lambda k: k["timestamp"])
    if len(kfs) == 1:
        return str(kfs[0][field])
    expr = str(kfs[-1][field])
    for a, b in zip(reversed(kfs[:-1]), reversed(kfs[1:])):
        t0, t1, v0, v1 = a["timestamp"], b["timestamp"], a[field], b[field]
        lerp = f"({v0}+({v1}-{v0})*(t-{t0})/{t1 - t0})"
        expr = f"if(lt(t,{t1}),{lerp},{expr})"
    return f"if(lt(t,{kfs[0]['timestamp']}),{kfs[0][field]},{expr})"


def build_blur_filter_complex(regions: list[BlurRegion], blur_strength: int = 20) -> str:
    """regions: list các BlurRegion model (đã có keyframes_json, start/end_time_seconds).
    Trả về chuỗi filter_complex dùng cho `ffmpeg -filter_complex "<...>" -map "[vout]"`."""
    if not regions:
        return ""

    parts = []
    current_label = "0:v"
    for i, region in enumerate(regions):
        kfs = sorted(region.keyframes_json, key=lambda k: k["timestamp"])
        w0, h0 = kfs[0]["w"], kfs[0]["h"]
        x_expr = _piecewise_expr(kfs, "x")
        y_expr = _piecewise_expr(kfs, "y")
        main_label, branch_label = f"main{i}", f"branch{i}"
        blurred_label, out_label = f"blurred{i}", f"out{i}"

        parts.append(f"[{current_label}]split=2[{main_label}][{branch_label}]")
        parts.append(
            f"[{branch_label}]crop=w={w0}:h={h0}:x='{x_expr}':y='{y_expr}',"
            f"boxblur={blur_strength}:2[{blurred_label}]"
        )
        parts.append(
            f"[{main_label}][{blurred_label}]overlay=x='{x_expr}':y='{y_expr}':"
            f"enable='between(t,{region.start_time_seconds},{region.end_time_seconds})'[{out_label}]"
        )
        current_label = out_label

    parts[-1] = parts[-1].replace(f"[{current_label}]", "[vout]")
    return ";".join(parts)
```
Lệnh ffmpeg đầy đủ: `ffmpeg -y -i <input> -filter_complex "<filter_complex>" -map "[vout]" -map 0:a -c:a copy <output>`.

**Nếu clip có nhiều vùng blur (>5) và render chậm/filter graph quá dài gây lỗi ffmpeg**: chuyển chiến lược sang "render theo segment" — chia video thành các đoạn theo mốc `start/end_time_seconds` của từng vùng, mỗi đoạn chỉ áp filter cho vùng đang active trong đoạn đó, rồi `concat`. Đánh giá thực tế khi có clip test dài thật (>2 phút) ở bước integration test bên dưới.

### 3. `app/video/ffmpeg_runner.py` — dùng chung cho các Phase 4/5/6/7

```python
FFMPEG_PROGRESS_RE = re.compile(r"time=(\d+):(\d+):(\d+\.\d+)")

def run_ffmpeg(args: list[str], total_duration_seconds: float, on_progress: ProgressCallback | None = None) -> None:
    cmd = ["ffmpeg", "-y", *args, "-progress", "pipe:1", "-nostats"]
    process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    for line in process.stdout:
        match = re.search(r"out_time_ms=(\d+)", line)   # `-progress pipe:1` in ra out_time_ms=... mỗi frame
        if match and on_progress and total_duration_seconds > 0:
            elapsed = int(match.group(1)) / 1_000_000
            on_progress(min(100.0, elapsed / total_duration_seconds * 100))
    process.wait()
    if process.returncode != 0:
        raise RuntimeError(f"ffmpeg exited {process.returncode}")
```
Dùng cờ `-progress pipe:1` (chuẩn ffmpeg, in `out_time_ms=` mỗi vài trăm ms) — đáng tin cậy hơn parse `-stats` mặc định.

### 4. `app/video/frame_extractor.py`

```python
def extract_frame_jpeg(video_path: Path, timestamp: float) -> bytes:
    cmd = ["ffmpeg", "-y", "-ss", str(timestamp), "-i", str(video_path), "-frames:v", "1", "-f", "image2", "-"]
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode(errors="replace")[-1000:])
    return result.stdout
```
Dùng cho frontend hiển thị frame nền trong canvas editor, và cho integration test verify vùng blur.

### 5. API

```
POST   /episodes/{id}/blur-regions        {keyframes: [{timestamp, x, y, w, h}, ...]}
                                           -> tự tính start/end_time_seconds từ min/max timestamp, tạo BlurRegion
GET    /episodes/{id}/blur-regions         -> list
PUT    /blur-regions/{id}                    {keyframes: [...]} -> ghi đè keyframes + start/end
DELETE /blur-regions/{id}
POST   /episodes/{id}/blur-regions/render     -> tạo Job(job_type=BLUR_RENDER), enqueue
GET    /episodes/{id}/frame?timestamp=1.5      -> image/jpeg (dùng frame_extractor, lấy từ AssetFile RAW_VIDEO)
GET    /episodes/{id}/video                     -> video/mp4, hỗ trợ HTTP Range (206) — thêm ở đợt rework UI 2026-08-14, xem mục riêng bên dưới
```

### 6. Frontend — `BlurCanvas.tsx` (tóm tắt hành vi, không phải full code)

> Xem `docs/frontend-conventions.md` trước — quy ước UI/API-client/testing dùng chung cho mọi Phase (component `JobProgress` tái dùng ở dòng "Render" bên dưới được định nghĩa tại đó).

- Load `GET /episodes/{id}/frame?timestamp={currentTime}` làm ảnh nền fabric.Canvas (`fabric.Image.fromURL`).
- Mỗi `BlurRegion` (state cục bộ) render 1 `fabric.Rect` có thể kéo/resize (`hasControls`), `on:modified` cập nhật `{x, y, w: width*scaleX, h: height*scaleY}` vào keyframe đang chọn ở `Timeline`.
- `Timeline.tsx`: thanh scrub theo `duration` video (lấy từ `AssetFile.metadata_json.duration_seconds`), nút "Thêm keyframe tại đây" ghi vị trí rectangle hiện tại vào mảng keyframes của region đang chọn.
- Nút "Lưu" gọi `PUT /blur-regions/{id}` (hoặc `POST` nếu region mới).
- Nút "Render" gọi `POST .../blur-regions/render`, theo dõi qua `WS /ws/jobs/{job_id}` (component tái dùng từ Phase 1).

## Test cần viết

**`tests/unit/test_keyframe_interpolation.py`**
- 2 keyframe `{t=1,x=100,...}`, `{t=3,x=300,...}` → `interpolate_region(kfs, 2.0)` → `x == 200` (giữa đúng tuyến tính).
- `t=0.5` (trước keyframe đầu) → clamp về giá trị `t=1`.
- `t=5` (sau keyframe cuối) → clamp về giá trị `t=3`.
- 3+ keyframe → kiểm tra đúng đoạn nào được chọn nội suy (test ở giữa đoạn 2, không lọt sang đoạn 1/3).
- `keyframes=[]` → trả `None`.

**`tests/unit/test_blur_filter_builder.py`**
- 1 region, 2 keyframe → assert chuỗi filter_complex trả về chứa đúng `crop=w=...:h=...`, `boxblur=`, `overlay=`, `enable='between(t,`, và kết thúc bằng `[vout]`.
- 2 region → assert filter graph có 2 lần `split`, label thứ 2 lấy input từ `out0` (chuỗi nối tiếp đúng), output cuối vẫn `[vout]`.
- `regions=[]` → trả chuỗi rỗng (không lỗi).
- Test riêng `_piecewise_expr`: input keyframes cố định → so sánh **chuỗi expression sinh ra khớp chính xác** với string kỳ vọng viết tay (không chỉ check `in`) — để bắt lỗi thứ tự nested if.

**`tests/unit/test_ffmpeg_progress_parsing.py`**
- Giả lập vài dòng output ffmpeg mẫu (`out_time_ms=1500000`, `out_time_ms=3000000`...) qua stdin giả (dùng script Python tạm in ra như test Phase 1) → assert `on_progress` nhận đúng % theo `total_duration_seconds`.

**`tests/integration/test_blur_render.py`** (không cần `@pytest.mark.smoke` — không gọi service ngoài, chỉ cần ffmpeg cài local, nhưng đánh dấu `@pytest.mark.integration` nếu muốn tách riêng khỏi unit)
- Chuẩn bị clip mẫu ~5s (tạo bằng `ffmpeg -f lavfi -i testsrc=duration=5:size=320x240:rate=25` ngay trong test qua `tmp_path`, KHÔNG cần file fixture có sẵn — testsrc sinh pattern có cạnh rõ để đo blur dễ).
- Tạo 1 `BlurRegion` cố định active `[1.0, 3.0]` tại 1 vị trí cố định (không di chuyển, để test đơn giản trước).
- Render qua `build_blur_filter_complex` + `run_ffmpeg`.
- Dùng `frame_extractor.extract_frame_jpeg` lấy frame tại `t=0.5` (trước active), `t=2.0` (giữa active), `t=4.0` (sau active).
- Đo độ mờ bằng **variance of Laplacian** tự viết (không cần OpenCV, chỉ cần `Pillow` + `numpy`, đã thêm vào `requirements.txt`):
  ```python
  def laplacian_variance(jpeg_bytes: bytes) -> float:
      img = np.asarray(Image.open(io.BytesIO(jpeg_bytes)).convert("L"), dtype=np.float64)
      kernel = np.array([[0,1,0],[1,-4,1],[0,1,0]])
      lap = scipy_convolve2d_or_manual(img, kernel)   # hoặc dùng vòng lặp numpy đơn giản trên ảnh nhỏ
      return lap.var()
  ```
- Assert `laplacian_variance(frame tại t=2.0) < laplacian_variance(frame tại t=0.5) * 0.5` (frame bị blur có variance thấp hơn rõ rệt so với frame không blur — dùng `testsrc` filter pattern có cạnh sắc nên chênh lệch sẽ rõ).

## Lệnh verify khi xong

```bash
cd backend
./.venv/Scripts/python.exe -m alembic upgrade head
./.venv/Scripts/python.exe -m pytest -v

cd frontend
npm test
npm run build
npm run dev   # test tay: vẽ 1 vùng blur, kéo, thêm keyframe, lưu, render, xem WS tiến độ
```

## Definition of Done

- [x] Unit test nội suy + filter builder pass, có test so khớp chuỗi expression chính xác (không chỉ substring lỏng lẻo). (`69 passed` backend suite)
- [x] Integration test render thật với `testsrc`, đo blur bằng Laplacian variance, pass.
- [x] Frontend: vẽ/kéo/resize rectangle, thêm ≥2 keyframe, lưu, gọi render thành công — verify qua API + Celery worker thật + ffmpeg thật (curl trực tiếp vào đúng endpoint UI gọi), KHÔNG qua click-through UI thật trong browser vì môi trường agent không có browser automation tool. Người dùng cần tự làm bước click-through khi thuận tiện (xem "Vấn đề tồn đọng").
- [x] Đã thử render clip dài hơn (~30s-1 phút) với ≥2 vùng blur để đánh giá hiệu năng filter graph — ghi nhận thời gian render vào `CHANGELOG.md`, quyết định có cần chuyển chiến lược "segment+concat" hay chưa. (~134s cho clip 313s, 2 vùng overlap — chưa cần đổi chiến lược)
- [x] `CHANGELOG.md` + `docs/README.md` cập nhật.

## Rework UI/UX Blur editor (2026-08-14) — CapCut-style, sau khi Phase 4 đã "Done"

Người dùng dùng thử bản Phase 4 "Done" và báo 4 vấn đề thật: (1) preview không hiển thị full khung hình, (2) kéo/thả bị lag/delay, (3) layout khó dùng — muốn theo pattern CapCut (video bên phải, tool bên trái), (4) preview blur không chính xác (chỉ là khung tô màu, không phải blur thật) — kèm yêu cầu review UI/UX bằng 1 skill GitHub cụ thể.

**Root cause xác nhận qua đọc code thật (không đoán):**
1. `BlurCanvas.tsx` cũ hardcode canvas `960x540`, nền là `FabricImage.fromURL(frameUrl(...))` — `frame_extractor.py` trích frame ở **độ phân giải gốc** (VD 1920x1080), Fabric vẽ background ở kích thước gốc từ (0,0) → canvas 960x540 chỉ thấy được góc trên-trái 960x540px của khung hình gốc. Đây là nguyên nhân trực tiếp của lỗi (1).
2. `Timeline.tsx` cũ gọi `onSeek` mỗi tick `onChange` của `<input type=range>`, mỗi tick trigger `useEffect` fetch lại JPEG frame qua network (ffmpeg extract + decode) — không debounce, không huỷ request cũ. Đây là nguyên nhân trực tiếp của lỗi (2).
3. Khung blur cũ là `fill: rgba(99,102,241,0.3)` — 1 hình chữ nhật tô màu phẳng, không phải blur — nguyên nhân lỗi (4).
4. Không có `<video>`/endpoint stream video nào tồn tại trước đó — preview chỉ là ảnh tĩnh fetch lại theo từng tick tua, không có Play/Pause.

**Quyết định kỹ thuật cho đợt rework:**
- Thêm `GET /episodes/{id}/video` (mới, `backend/app/api/videos.py`) — stream file MP4 thật, hỗ trợ HTTP Range/206 (Starlette `FileResponse` pin ở 0.38.6 **không** tự hỗ trợ Range — xác nhận qua test thật trả 200 thay vì 206 — nên phải tự parse header `Range` + trả `StreamingResponse` 206 thủ công). Nhờ vậy trình duyệt tua video qua `<video>` element native, **không tốn network per-tick** nữa — giải quyết tận gốc lỗi (2), không chỉ giảm nhẹ.
- Tách 2 không gian toạ độ: "video-native pixel space" (lưu DB/API, ffmpeg dùng trực tiếp, không đổi) và "display space" (kích thước CSS thật trên màn hình, responsive qua `ResizeObserver`, KHÔNG hardcode 960x540 nữa) — chuyển đổi qua `scale = displayWidth / videoNativeWidth` tại 2 hàm thuần `toDisplayBox`/`toNativeBox` (`editor/coordinateScale.ts`, có unit test). Container luôn giữ đúng `aspect-ratio: videoWidth/videoHeight` nên full khung hình luôn hiển thị đúng tỉ lệ — giải quyết lỗi (1).
- `BlurPreviewOverlay.tsx` (mới): `<div>` dùng CSS `backdrop-filter: blur(20px)` đè lên đúng vị trí khung đang kéo/chọn, update real-time theo cả `object:moving`/`object:scaling` (không chỉ `object:modified`) — cho cảm giác blur sống động khi kéo. **Lưu ý đã ghi rõ trong code**: đây là xấp xỉ hình ảnh, KHÔNG pixel-identical với kernel `boxblur` của ffmpeg (muốn WYSIWYG tuyệt đối cần server-side render preview, ngoài phạm vi đợt rework này).
- Layout 2 cột kiểu CapCut: `BlurEditor.tsx` chia trái (region list, save/delete, Render, `JobProgress`, width cố định `lg:w-64`) / phải (video preview + Timeline, `flex-1`), stack dọc dưới `lg` breakpoint (~1024px) để không vỡ trên màn hẹp.
- Khung chọn vùng (`fabric.Rect`) giờ chỉ là viền mảnh trong suốt (bỏ `fill` tô màu) vì lớp `BlurPreviewOverlay` phía dưới đã thể hiện đúng hiệu ứng — resize theo mọi hướng (trái/phải/trên/dưới) vẫn qua control mặc định của Fabric (`hasControls: true`), không cần code thêm vì Fabric đã hỗ trợ sẵn 8 handle quanh rectangle.

**Về yêu cầu "dùng skill UI trên GitHub" (`nextlevelbuilder/ui-ux-pro-max-skill`)**: đã `WebFetch` `SKILL.md` của repo này — đây là 1 **CLI tool** cần cài đặt/chạy độc lập (`--design-system`, `--domain color`...), không phải file hướng dẫn thuần có thể đọc và làm theo trực tiếp, và không được đăng ký như 1 Skill khả dụng trong phiên làm việc này → **không thể chạy thật công cụ này**. Thay vào đó áp dụng thủ công checklist ưu tiên mà `SKILL.md` mô tả (P1-2: contrast 4.5:1, keyboard nav, ARIA, touch target ≥44×44px; P3-5: performance/consistency/mobile-first) làm 1 pass review trên UI mới — xem kết quả review bên dưới. Đây là **⚠️ GIẢ ĐỊNH — CẦN XÁC NHẬN** người dùng có chấp nhận cách xử lý này không (không chạy được đúng nghĩa "skill" như yêu cầu gốc).

**Kết quả UI/UX checklist pass (thủ công):**
- Nút Play/Pause (`Timeline.tsx`): shadcn `size="icon-lg"` mặc định `size-10` (40px) — chưa đạt 44px. Đã fix bằng override `className="size-11"` (44px, dùng `tailwind-merge` để ghi đè an toàn, không sửa file `button.tsx` dùng chung toàn app) — có `aria-label` động "Play"/"Pause".
- Ô tua thời gian: `<input type=range aria-label="Seek time">` — điều hướng bàn phím native (mũi tên trái/phải) hoạt động sẵn.
- Nút xoá keyframe (badge "×"): giữ nguyên kích thước nhỏ hiện có (không đạt 44px) — chấp nhận có chủ đích vì đây là action phụ trong 1 danh sách chip có thể nhiều phần tử, bump lên 44px sẽ vỡ layout danh sách; đã có `aria-label` mô tả rõ + bàn phím tiếp cận được (native `<button>`).
- Contrast: không đổi token màu nào, dùng nguyên bộ token shadcn hiện có (đã compliant từ trước, xem `docs/frontend-conventions.md`).
- Responsive: layout 2 cột chuyển thành xếp dọc dưới `lg` (1024px) qua Tailwind `flex-col lg:flex-row`.
- Không thêm component library thứ 2 — chỉ thêm đúng 1 component shadcn mới cần thiết (`Separator`, qua `npx shadcn@3.8.5 add separator`).

## Nhật ký triển khai thực tế

_(Cập nhật liên tục trong lúc code — mỗi dòng: ngày + việc đã làm/quyết định đáng chú ý. Không dồn đến cuối Phase mới ghi.)_

- 2026-08-13: Thêm `start_time_seconds`/`end_time_seconds` vào `BlurRegion` model, generate + chạy migration `f35aa2c23113` (kiểm tra bảng `blur_regions` rỗng trước khi apply cột NOT NULL, an toàn).
- 2026-08-13: Implement `app/video/keyframe.py`, `ffmpeg_runner.py`, `blur_filter_builder.py`, `frame_extractor.py` đúng theo pseudocode trong doc.
- 2026-08-13: Signature thật của `build_blur_filter_complex` là `(regions, blur_strength=20) -> str`, KHÔNG có tham số `video_w`/`video_h` như mục "Cấu trúc file cần tạo" liệt kê ban đầu — không cần vì `crop`/`overlay` dùng toạ độ pixel tuyệt đối lấy thẳng từ keyframes, không cần biết kích thước khung hình. Đã sửa lại dòng liệt kê file cho khớp.
- 2026-08-13: Implement `blur_render_service.py` + `blur_tasks.py`, thêm `JobType.BLUR_RENDER: render_blur_task` vào `JOB_TYPE_TASKS` trong `app/api/jobs.py` (đủ điều kiện vì task chỉ cần `episode_id`+`job_id`, regions đọc lại từ DB). Khi `regions` rỗng, service fallback sang `-c copy` remux thay vì `-filter_complex` (tránh lệnh ffmpeg không hợp lệ khi filter_complex là chuỗi rỗng) — quyết định hợp lý suy ra, doc không có mô tả case này ở tầng service.
- 2026-08-13: Implement schemas (`schemas/blur_region.py`) + API routers (`api/blur_regions.py`, `api/frames.py`), đăng ký vào `main.py`.
- 2026-08-13: Thêm `Pillow==10.4.0`, `numpy==2.1.1` vào `requirements.txt`, cài qua venv — lưu ý: `numpy` trước đó đã có transitive version `2.4.6` (qua dependency khác, có thể `faster-whisper`), pin về `2.1.1` đã downgrade nó. Chạy lại toàn bộ `pytest` baseline (56 tests) sau downgrade — vẫn pass, không phát sinh lỗi tương thích.
- 2026-08-13: Viết 3 file unit test đúng theo danh sách case trong mục "Test cần viết" (`test_keyframe_interpolation.py`, `test_blur_filter_builder.py` — bao gồm test so khớp chuỗi `_piecewise_expr` chính xác tuyệt đối, `test_ffmpeg_progress_parsing.py` — monkeypatch `subprocess.Popen` để chạy script Python giả thay vì gọi ffmpeg thật, theo đúng pattern `test_runner_progress_parsing.py` của Phase 1).
- 2026-08-13: Viết `tests/integration/test_blur_render.py`. Lần chạy đầu tiên **FAIL** với lỗi ffmpeg thật `"No option name near 'if(lt(t'"` — nguyên nhân: chuỗi biểu thức `x=`/`y=` sinh bởi `_piecewise_expr` chứa dấu `,` (từ `if(lt(t,...),...)`), mà ffmpeg filtergraph parser dùng `,` để phân tách nhiều filter trong cùng 1 chain, nên bị hiểu nhầm là kết thúc filter `crop`/`overlay` giữa chừng. **Fix**: bọc `x_expr`/`y_expr` trong dấu nháy đơn khi gán vào option (`x='{x_expr}'`), giống cách doc đã làm sẵn với `enable='between(t,...)'`. Đây là sai khác thật giữa doc pseudocode và hành vi ffmpeg thật — đã sửa cả `blur_filter_builder.py` lẫn code mẫu trong doc (mục 2).
- 2026-08-13: Sau khi fix quote, integration test vẫn FAIL ở bước assert Laplacian variance (chỉ giảm từ ~1702 xuống ~1535, không đạt ngưỡng `< 0.5x`) — nguyên nhân: đo variance trên **toàn khung hình 320x240** trong khi vùng blur chỉ chiếm 100x100 px, chênh lệch bị pha loãng gần hết. **Fix**: crop ảnh JPEG về đúng bounding box vùng blur (`(50,50,150,150)`) trước khi tính Laplacian variance. Sau fix, test pass (`1 passed`). Đánh dấu ⚠️ GIẢ ĐỊNH ở mục dưới vì doc gốc không nói rõ đo variance trên vùng nào.
- 2026-08-13: Chạy full backend suite sau khi thêm test mới: `69 passed, 5 deselected`. `alembic current` xác nhận đang ở head (`f35aa2c23113`).
- 2026-08-13: Backend xong hoàn toàn. Bắt đầu frontend: cài `fabric@^7.4.0` (ship sẵn TS types, không cần `@types/fabric`), viết `api/blurRegions.ts` (CRUD + render) và `api/frames.ts` (không dùng `apiFetch` vì endpoint trả `image/jpeg` thô, không phải JSON — export thẳng hàm build URL `frameUrl(episodeId, timestamp)` cho `<img src>`/fabric dùng trực tiếp). `api/blurRegions.test.ts` — 5/5 pass.
- 2026-08-13: Implement `editor/useBlurRegions.ts` — hook React Query quản lý state "draft region" cục bộ (đồng bộ từ `listBlurRegions` qua `useEffect`), `DraftRegion { id: number | null; keyframes }` với `id: null` nghĩa là vùng mới chưa lưu (quyết định `saveRegion` gọi `createBlurRegion` hay `updateBlurRegion` dựa vào `id`). Export riêng `addOrUpdateKeyframe`/`removeKeyframeAt` (pure function) để unit test độc lập không cần mount hook.
- 2026-08-13: Viết `editor/useBlurRegions.test.ts`. Lỗi đầu tiên: file `.ts` chứa JSX (`<QueryClientProvider>...</QueryClientProvider>`) trong hàm `wrapper` cho `renderHook` — oxc/vite parse lỗi `Expected > but found Identifier` vì `.ts` không bật JSX transform (chỉ `.tsx` mới bật). Sửa bằng `createElement(QueryClientProvider, {client}, children)` thay vì JSX, giữ đúng tên file `.ts` như doc yêu cầu thay vì đổi sang `.tsx`. Sau fix: `6 passed` (2 test pure function `addOrUpdateKeyframe`/`removeKeyframeAt` + 4 test hook qua `renderHook` với mock `vi.spyOn` trên `api/blurRegions`).
- 2026-08-13: Implement `editor/BlurCanvas.tsx` dùng fabric v7 API (`Canvas`, `Rect`, `FabricImage.fromURL`, `canvas.getScenePoint(e)` — v7 đổi tên từ `getPointer`). Hành vi: nền là frame ảnh lấy qua `frameUrl(episodeId, currentTime)`; khi chưa có region nào chọn (`activeBox=null`), người dùng có thể **vẽ rectangle mới** bằng kéo chuột (`mouse:down`/`mouse:move`/`mouse:up`, bỏ qua nếu kích thước < 5px) → gọi `onBoxCreate`; khi đã có `activeBox` (region đang chọn, vị trí đã nội suy tại `currentTime`), render 1 `fabric.Rect` có `hasControls=true` để kéo/resize, `object:modified` → `rectToBox()` (nhân `width*scaleX`/`height*scaleY` đúng theo mô tả doc) → gọi `onBoxChange`. Export `rectToBox` riêng để unit test không cần mount canvas thật.
- 2026-08-13: Viết `editor/BlurCanvas.test.tsx` — mock toàn bộ module `'fabric'` bằng `vi.hoisted()` (bắt buộc vì `vi.mock` factory bị hoist lên đầu file, class khai báo thường không hoist được, phải bọc trong `vi.hoisted`) với `FakeCanvas`/`FakeRect` giả lập tối thiểu (`on`/`add`/`remove`/`getScenePoint`/`fire`) — lý do phải mock thay vì test qua canvas thật: jsdom không có polyfill Canvas 2D context (không cài package `canvas`), fabric sẽ lỗi khi mount thật. 5 test: vẽ rectangle mới qua mouse down/move/up → đúng toạ độ; kéo nhỏ hơn `MIN_DRAW_SIZE` bị bỏ qua; `object:modified` trên rect đang active → `onBoxChange` đúng toạ độ (có nhân scale); `object:modified` trên object khác → không gọi; `rectToBox` nhân đúng `scaleX`/`scaleY`. Chạy `npx vitest run src/editor/BlurCanvas.test.tsx` → `5 passed`. Lỗi build đầu tiên: dùng tên class (`FakeCanvas`/`FakeRect`) trực tiếp làm type annotation bị lỗi TS2749 (class được suy luận qua `vi.hoisted()` return chỉ còn là value, không giữ được dùng làm type) — sửa bằng `InstanceType<typeof FakeCanvas>`.
- 2026-08-13: Implement `editor/Timeline.tsx` (thanh scrub `<input type="range">`, nút "Add keyframe here", danh sách badge keyframe có nút xoá) — component thuần không gọi API, không cần mock gì đặc biệt nên **không viết file test riêng** (doc không liệt kê `Timeline.test.tsx` trong danh sách file cần tạo, chỉ liệt kê `BlurCanvas.test.tsx` + `useBlurRegions.test.ts`).
- 2026-08-13: Implement `editor/BlurEditor.tsx` — component **không có trong danh sách file gốc của doc**, tự quyết định thêm để gom `BlurCanvas` + `Timeline` + `useBlurRegions` + nút Save/Render/Delete region + `JobProgress` thành 1 khối UI hoàn chỉnh, thay vì nhét toàn bộ logic thẳng vào `ProjectDetailPage.tsx` (theo đúng cách `SubtitleSection` đã tách trong cùng file cho Phase 3) — quyết định cấu trúc file nội bộ, không ảnh hưởng hành vi/API nên không dừng lại hỏi (theo CLAUDE.md mục 1 phần "phân biệt rõ"). Nội suy vị trí region đang chọn tại `currentTime` (dùng lại đúng công thức clamp 2 đầu + tuyến tính giống `interpolate_region` phía backend, viết lại bằng TS vì cần chạy phía client để hiển thị rect đúng vị trí khi tua timeline). Wire vào `ProjectDetailPage.tsx`: render `<BlurEditor episode={episode} />` ngay dưới `SubtitleSection`, cùng điều kiện `episode.status === 'ready'`.
- 2026-08-13: Chạy `npx vitest run` toàn bộ frontend sau khi thêm các file trên: `12 test files, 48 passed`. Chạy `npm run build`: lỗi TS2749 ở `BlurCanvas.test.tsx` (mô tả ở trên) — sau fix, build pass (`tsc -b && vite build` thành công, bundle 656KB — có cảnh báo kích thước chunk >500KB của Vite, không phải lỗi, không xử lý ở Phase này vì ngoài phạm vi).
- 2026-08-13: **Bug fix**: phát hiện `app/core/celery_app.py` thiếu `"app.tasks.translate_tasks"` và `"app.tasks.blur_tasks"` trong list `include=[...]` của `Celery(...)` — nghĩa là 1 Celery worker thật khởi động sẽ **không đăng ký** `render_blur_task`/`translate_subtitle_task`, khiến job render/dịch dispatch qua queue thật sẽ lỗi "unregistered task" (dù test backend vẫn pass vì test gọi thẳng hàm task, không qua worker thật). Phát hiện khi chuẩn bị test render thật qua Celery worker thật (bước dưới). Đã fix, xác nhận qua log khởi động worker thấy đủ 4 task trong `[tasks]`.
- 2026-08-13: **Test tay end-to-end qua API + Celery worker thật + ffmpeg thật** (thay cho test qua browser UI thật — không có browser automation tool trong môi trường này, xem mục "Vấn đề tồn đọng"): dùng video Bilibili thật đã có sẵn từ Phase 1 (`data/storage/1/BV1uv411q7Mv.mp4`, ffprobe xác nhận duration=313.386500s, 1920x1080, hevc) làm input, thoả yêu cầu DoD "clip dài ~30s-1 phút" (thực tế còn dài hơn, ~5.2 phút — đánh giá hiệu năng thực tế hơn). Tạo 2 vùng blur qua `POST /episodes/1/blur-regions` thật (không thao tác DB trực tiếp): Region 1 — 3 keyframe `t=5→45s` (box quanh (600,300)-(900,500), di chuyển 3 điểm); Region 2 — 2 keyframe `t=10→40s` (box quanh (900,600)-(1150,850)), overlap thời gian với Region 1 để test filter graph có ≥2 vùng active đồng thời. Gọi `POST /episodes/1/blur-regions/render` → tạo Job id=4 (BLUR_RENDER), theo dõi qua `GET /jobs/4` tới khi `status=SUCCESS`.
  - **Thời gian render thật** (tính từ `jobs.created_at`→`jobs.updated_at` trong DB, không dùng timestamp shell): `2026-08-13 16:41:48.419290` → `2026-08-13 16:44:02.377731` ≈ **134 giây (~2 phút 14s)** cho video 313.4s, 1920x1080, 2 vùng blur overlap, 5 keyframe tổng. Output `data/storage/1/blurred.mp4` (159,728,324 bytes), `ffprobe` xác nhận duration khớp chính xác input (313.386500s) — không bị lệch/mất audio-video sync.
  - **Verify blur đúng cả không gian lẫn thời gian** bằng Laplacian variance (cùng công thức thủ công không cần scipy như `_laplacian_variance` trong `test_blur_render.py`), so sánh **cùng bounding box, cùng timestamp** giữa video gốc chưa blur và video đã render (không so giữa các timestamp khác nhau trong cùng 1 file — nội dung cảnh thay đổi theo thời gian ở video thật sẽ gây sai lệch, đã tự phát hiện lỗi này ở lần đo đầu và sửa lại đúng phương pháp):
    ```
    region1 box (600,300,900,500): t=2 (trước active) orig=5.6 blurred=5.2 ratio=0.941 (~không đổi, đúng — chưa active)
                                     t=25 (đang active) orig=439.9 blurred=5.4 ratio=0.012 (giảm ~81 lần, đúng — blur áp)
                                     t=60 (sau active)  orig=37.6 blurred=29.0 ratio=0.771 (gần 1, lệch nhỏ do nén lại video — đúng, không blur)
    region2 box (900,600,1150,850): t=3 (trước active) orig=93.0 blurred=87.5 ratio=0.941
                                     t=10 (đang active) orig=14.2 blurred=1.8  ratio=0.130 (giảm ~8 lần)
                                     t=60 (sau active)  orig=21.4 blurred=17.8 ratio=0.833
    ```
    Kết luận: filter graph áp blur đúng vùng, đúng khoảng thời gian active (`enable='between(t,...)'` hoạt động đúng trên video thật, không phải chỉ trên `testsrc` tổng hợp), tắt blur chính xác ngoài khoảng active (ratio ~0.77-0.94, chênh lệch nhỏ còn lại chỉ do re-encode chứ không phải blur). Với 313s video + 2 vùng overlap, ~134s render — chưa cần chuyển sang chiến lược segment+concat (ngưỡng lo ngại trong doc là >5 vùng); để dành đánh giá lại nếu thực tế có nhiều vùng hơn.

- 2026-08-14: Implement `backend/app/api/videos.py` (`GET /episodes/{id}/video`). Lần viết đầu chỉ dùng `FileResponse` thẳng, giả định Starlette tự hỗ trợ `Range` — test `test_get_video_range_request_returns_206` FAIL thật (trả 200 thay vì 206). Kiểm tra `starlette.__version__` = `0.38.6` — xác nhận version pin không hỗ trợ. Fix: tự parse `Range` header (regex `bytes=(\d*)-(\d*)`), trả `StreamingResponse` 206 thủ công, đọc file theo chunk 1MB. Viết `tests/unit/test_videos_api.py` (4 test: not-found episode, no-asset, full 200, range 206) — 4/4 pass. Đăng ký router vào `main.py`. Full backend suite sau khi thêm: `73 passed, 5 deselected` (tăng từ 69).
- 2026-08-14: Frontend — thêm `api/videos.ts` (`videoUrl(episodeId)`, pattern giống `frames.ts` nhưng trả URL thẳng thay vì gọi `apiFetch` vì endpoint trả binary, dùng thẳng cho `<video src>`). Thêm `editor/coordinateScale.ts` (`toDisplayBox`/`toNativeBox`, pure function, có unit test `coordinateScale.test.ts`).
- 2026-08-14: Viết lại toàn bộ `editor/BlurCanvas.tsx` — bỏ hẳn `FabricImage.fromURL(frameUrl(...))`, thay bằng `<video>` thật (từ `videoUrl`) làm nền + `fabric.Canvas` trong suốt đè lên trên cùng kích thước (đo qua `ResizeObserver` trên container, khớp `aspect-ratio` thật của video). Thêm props mới: `videoWidth`, `videoHeight`, `isPlaying`, `onTimeUpdate` (throttle qua `requestAnimationFrame` để tránh re-render quá dày mỗi `timeupdate`). Seek qua `video.currentTime = t` trực tiếp (guard `Math.abs(diff) > 0.05` để tránh vòng lặp phản hồi giữa prop và sự kiện `timeupdate`) — hoàn toàn cục bộ, không network.
- 2026-08-14: Thêm `editor/BlurPreviewOverlay.tsx` (mới) — `<div>` CSS `backdrop-filter: blur(20px)`, đặt giữa `<video>` và canvas Fabric tương tác, nhận `box` ở display-space, update theo `liveBox` (khi đang kéo/resize) hoặc `activeBox` đã nội suy (khi đứng yên).
- 2026-08-14: Xác nhận `editor/Timeline.tsx` (đã có sẵn từ trước session này, có `isPlaying`/`onTogglePlay` prop + nút Play/Pause) khớp đúng thiết kế cần — không cần viết lại logic, chỉ chỉnh kích thước nút Play/Pause cho đạt touch target (xem mục UI/UX checklist).
- 2026-08-14: Viết lại `editor/BlurEditor.tsx` — layout 2 cột CapCut-style, thêm state `isPlaying`, tính `videoWidth`/`videoHeight` từ `rawVideo.metadata_json.width/height` (cùng field đã dùng cho `duration_seconds`), truyền đủ prop mới xuống `BlurCanvas`/`Timeline`. `handleSeek` set `isPlaying=false` khi người dùng tua tay (tránh video tiếp tục phát trong lúc đang kéo thanh scrub, hành vi trực quan hơn giống CapCut) — quyết định UX nhỏ, không có trong plan gốc, không ảnh hưởng cấu trúc dữ liệu nên không dừng lại hỏi.
- 2026-08-14: Thêm shadcn `Separator` qua `npx shadcn@3.8.5 add separator` (component mới hợp lệ theo quy ước — dùng làm đường phân cách trong sidebar trái).
- 2026-08-14: Viết lại hoàn toàn `BlurCanvas.test.tsx` cho model mới (video+scale thay vì background image) — thêm `FakeResizeObserver` giả lập (không có sẵn trong jsdom, stub qua `vi.stubGlobal('ResizeObserver', ...)` giống pattern `FakeWebSocket` đã dùng cho `JobProgress`), mock `HTMLMediaElement.prototype.play/pause` (jsdom không implement, `play()` thật sẽ throw/trả undefined làm vỡ `.catch()` trong component). Thêm mới `coordinateScale.test.ts`, `BlurPreviewOverlay.test.tsx`, `Timeline.test.tsx` (trước đó chưa có file test riêng cho Timeline). Chạy `npx vitest run`: `15 test files, 60 passed`. Chạy `npm run build`: `tsc -b && vite build` pass sạch, không lỗi type.
- 2026-08-14: UI/UX checklist pass thủ công (xem mục riêng "Rework UI/UX" ở trên) — fix touch target nút Play/Pause lên 44px, xác nhận contrast/keyboard-nav/aria không cần đổi.

## Vấn đề tồn đọng / Sai khác so với plan

_(Bug chưa fix, thiếu fixture/dependency cần tự chuẩn bị, giả định chưa xác nhận (đánh dấu ⚠️ GIẢ ĐỊNH), rủi ro phát hiện thêm ngoài dự kiến, đề xuất cho Phase sau.)_

- ⚠️ GIẢ ĐỊNH — CẦN XÁC NHẬN: `tests/integration/test_blur_render.py` đo Laplacian variance chỉ trong bounding box của vùng blur (crop `(50,50,150,150)` trên khung 320x240), không phải toàn khung hình như câu chữ gốc trong doc ngụ ý. Lý do: đo toàn khung hình khiến chênh lệch bị pha loãng tới mức không đo được (vùng blur chỉ ~13% diện tích khung hình). Coi đây là cách đo hợp lý hơn cho mục đích test, nhưng cần người dùng xác nhận đây đúng là điều muốn kiểm chứng (chứ không phải dấu hiệu blur "quá yếu" ở toàn khung hình).
- Frontend code sau đợt rework (fabric.js, `BlurCanvas.tsx`, `Timeline.tsx`, `BlurEditor.tsx`, `BlurPreviewOverlay.tsx`, `coordinateScale.ts`, `useBlurRegions.ts` không đổi) đã xong, `npm test` (15 test files, 60 passed) + `npm run build` pass thật. Backend (`GET /episodes/{id}/video`) đã có test thật (4/4 pass, full suite 73 passed). **Vẫn chưa test tay click-through qua UI thật trong trình duyệt** (`npm run dev`) — môi trường agent này không có browser automation tool (giới hạn đã ghi nhận từ Phase 3). Người dùng cần tự làm bước này khi thuận tiện — các điểm cụ thể cần xác nhận bằng mắt cho đúng đợt rework này (không chỉ luồng cũ): (1) toàn bộ khung hình video hiển thị đầy đủ, không bị crop góc trên-trái; (2) kéo thanh tua / kéo-resize khung blur mượt, không còn giật/delay; (3) bấm Play, video phát thật + khung blur (nếu có vùng đang chọn) bám theo đúng vị trí; (4) khung đang kéo/resize có hiệu ứng mờ (backdrop-filter) hiển thị sống động ngay trong lúc kéo, không phải chỉ có viền; (5) layout 2 cột giống CapCut (trái: region list/nút, phải: video+timeline). Lưu ý: cổng `5173` trên máy dev có thể vẫn bị 1 project khác ("SuperMart POS") chiếm — cần tắt process đó hoặc chạy `npm run dev -- --port <khác>` để test.
- ⚠️ GIẢ ĐỊNH — CẦN XÁC NHẬN: yêu cầu gốc "dùng skill UI trên GitHub" (`ui-ux-pro-max-skill`) không thể chạy thật (là CLI tool cần cài đặt riêng, không phải file hướng dẫn/Skill khả dụng trong phiên này) — đã áp dụng thủ công checklist ưu tiên mà skill đó mô tả (contrast/keyboard/ARIA/touch-target/consistency/responsive) làm 1 pass review thay thế, xem mục "Rework UI/UX" ở trên. Cần người dùng xác nhận cách xử lý thay thế này có chấp nhận được không, hoặc chỉ ra cách chạy đúng skill gốc nếu có công cụ/quyền truy cập mà agent hiện chưa biết.
- CSS `backdrop-filter: blur(20px)` dùng cho preview là **xấp xỉ hình ảnh**, không pixel-identical với kernel `boxblur` thật của ffmpeg khi render — đã ghi rõ trong code (`BlurPreviewOverlay.tsx`) và ở đây để không ai hiểu nhầm là WYSIWYG tuyệt đối. Nếu cần khớp pixel-chính-xác, hướng giải quyết là render preview phía server (ngoài phạm vi đợt rework này).
- Nút xoá keyframe (badge "×" trong `Timeline.tsx`) chưa đạt touch target 44×44px theo checklist — quyết định có chủ đích giữ nguyên (action phụ, trong danh sách chip có thể nhiều phần tử, bump kích thước sẽ vỡ layout) — xem chi tiết mục "Rework UI/UX".
- Đã render thử clip dài thật (~5.2 phút, dài hơn yêu cầu DoD "~30s-1 phút") với 2 vùng blur overlap — xem nhật ký. Thời gian render ~134s, không phát sinh vấn đề hiệu năng, chưa cần chuyển chiến lược segment+concat.
- Phát hiện thêm ngoài dự kiến: lúc chuẩn bị test render thật phát hiện `celery_app.py` thiếu đăng ký `blur_tasks`/`translate_tasks` trong `include=[...]` — đã fix (xem nhật ký). Đây là bug có thật từ trước (không phải do Phase 4 gây ra — thiếu cả `translate_tasks` từ Phase 3), chỉ lộ ra khi chạy qua Celery worker thật thay vì gọi thẳng hàm task trong test.
- ⚠️ GIẢ ĐỊNH — CẦN XÁC NHẬN: `BlurCanvas.tsx` chỉ cho phép **1 rectangle "đang active" tại 1 thời điểm** (region đang chọn) — muốn sửa region khác phải bấm chọn lại (không hiển thị đồng thời nhiều rectangle của nhiều vùng cùng lúc trên canvas). Doc gốc mục 6 không nói rõ có cần hiển thị đồng thời tất cả vùng hay chỉ vùng đang chọn; chọn hướng đơn giản hơn (1 rect active) để giảm độ phức tạp quản lý nhiều fabric.Rect + tránh nhầm lẫn khi kéo/resize. Cần người dùng xác nhận có cần hiển thị đồng thời tất cả các vùng (mờ/khoá) làm tham chiếu hay không.
- `BlurEditor.tsx` không có trong danh sách file gốc của phase doc — tự thêm để gom các thành phần frontend thành 1 component hoàn chỉnh thay vì nhét thẳng vào `ProjectDetailPage.tsx` (quyết định cấu trúc file nội bộ, không ảnh hưởng hành vi/API).
