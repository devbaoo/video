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
    blur_filter_builder.py        # build_blur_filter_complex(regions, video_w, video_h) -> str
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
            f"[{branch_label}]crop=w={w0}:h={h0}:x={x_expr}:y={y_expr},"
            f"boxblur={blur_strength}:2[{blurred_label}]"
        )
        parts.append(
            f"[{main_label}][{blurred_label}]overlay=x={x_expr}:y={y_expr}:"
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

- [ ] Unit test nội suy + filter builder pass, có test so khớp chuỗi expression chính xác (không chỉ substring lỏng lẻo).
- [ ] Integration test render thật với `testsrc`, đo blur bằng Laplacian variance, pass.
- [ ] Frontend: vẽ/kéo/resize rectangle, thêm ≥2 keyframe, lưu, gọi render thành công qua UI thật (test tay, ghi lại kết quả vào báo cáo).
- [ ] Đã thử render clip dài hơn (~30s-1 phút) với ≥2 vùng blur để đánh giá hiệu năng filter graph — ghi nhận thời gian render vào `CHANGELOG.md`, quyết định có cần chuyển chiến lược "segment+concat" hay chưa.
- [ ] `CHANGELOG.md` + `docs/README.md` cập nhật.

## Nhật ký triển khai thực tế

_(Cập nhật liên tục trong lúc code — mỗi dòng: ngày + việc đã làm/quyết định đáng chú ý. Không dồn đến cuối Phase mới ghi.)_

- (chưa có)

## Vấn đề tồn đọng / Sai khác so với plan

_(Bug chưa fix, thiếu fixture/dependency cần tự chuẩn bị, giả định chưa xác nhận (đánh dấu ⚠️ GIẢ ĐỊNH), rủi ro phát hiện thêm ngoài dự kiến, đề xuất cho Phase sau.)_

- (chưa có)
