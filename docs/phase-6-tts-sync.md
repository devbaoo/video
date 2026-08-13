# Phase 6 — Text-to-Speech thuyết minh + đồng bộ timestamp (Phase khó nhất)

## Verify trước khi bắt đầu

```bash
cd backend && ./.venv/Scripts/python.exe -m pytest -v
```

## Mục tiêu

Sinh audio thuyết minh Việt từng dòng từ `.srt` Việt (Phase 3), đồng bộ khớp khung thời gian gốc theo chiến lược cascading 4 bước đã chốt trong `PLAN.md` mục "Phase 6", ghép thành 1 track, trộn với audio nền gốc.

## Cài thêm dependency

```
edge-tts==6.1.19
```
(ffmpeg `atempo` filter đã có sẵn từ ffmpeg cài ở Phase 1 — không cần cài thêm gì cho time-stretch.)

## Nhắc lại chiến lược đã chốt (xem `PLAN.md` để hiểu rationale đầy đủ) — đây là spec để code theo

**Hằng số ngưỡng** (đặt trong `app/tts/sync_adjuster.py`, có thể tinh chỉnh sau khi có số liệu thực nghiệm — xem mục "Câu hỏi còn mở" trong `PLAN.md`):
```python
SYNC_OK_TOLERANCE = 0.03          # ratio trong [0.97, 1.03] -> coi như khớp, không can thiệp
RATE_ADJUST_MAX_PERCENT = 30       # edge-tts rate tối đa ±30%
ATEMPO_MAX_ADDITIONAL = 0.15        # atempo bổ sung tối đa ±15% sau khi đã rate-adjust
```

**Thuật toán `sync_line()`** (mô tả tuần tự — implement đúng theo thứ tự này):
1. `target_duration = line.end_seconds - line.start_seconds`.
2. Generate audio với `rate_percent=0` (qua cache nếu đã có) → đo `actual_duration` bằng ffprobe.
3. `ratio = target_duration / actual_duration`.
4. Nếu `ratio` trong `[1-SYNC_OK_TOLERANCE, 1+SYNC_OK_TOLERANCE]` → **xong**, dùng audio này nguyên bản.
5. Ngược lại: tính `rate_percent = clip(round((ratio - 1) * 100), -RATE_ADJUST_MAX_PERCENT, RATE_ADJUST_MAX_PERCENT)`, generate lại (qua cache) với rate này → đo lại `actual_duration_2`, `ratio_2 = target_duration / actual_duration_2`.
6. Nếu `ratio_2` trong ngưỡng OK → **xong**, dùng audio rate đã điều chỉnh.
7. Ngược lại: tính `atempo_factor = actual_duration_2 / target_duration` (atempo > 1 = tăng tốc/rút ngắn). Nếu `atempo_factor` trong `[1-ATEMPO_MAX_ADDITIONAL, 1+ATEMPO_MAX_ADDITIONAL]` → áp `atempo` bằng ffmpeg lên audio đã rate-adjust → **xong**.
8. Ngược lại (vẫn lệch sau cả rate+atempo tối đa): thử "mượn" khoảng lặng dòng kế tiếp — `available_slack = next_line.start_seconds - line.end_seconds` (0 nếu là dòng cuối). Nếu `available_slack > 0`: tính lại với `target_duration_extended = target_duration + min(available_slack, phần_còn_thiếu)`, lặp lại bước 7 (chỉ atempo, KHÔNG rate lại) với target mới.
9. Nếu vẫn không đủ → **`sync_warning=True`**, dùng audio ở trạng thái tốt nhất đã đạt được (rate max + atempo max), ghi `warning_detail` với số ms lệch cụ thể. **Không cắt bớt nội dung tự động.**

## Data model mới — `TtsCache`

```python
# app/models/tts_cache.py
class TtsCache(TimestampMixin, Base):
    __tablename__ = "tts_cache"
    id: Mapped[int] = mapped_column(primary_key=True)
    content_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    voice: Mapped[str] = mapped_column(String(100), nullable=False)
    rate_percent: Mapped[int] = mapped_column(Integer, nullable=False)
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    duration_seconds: Mapped[float] = mapped_column(Float, nullable=False)
```
`content_hash = sha256(f"{text}|{voice}|{rate_percent}")`. Export trong `app/models/__init__.py`, generate + chạy migration.

## Settings mới

```python
tts_default_voice: str = "vi-VN-HoaiMyNeural"
tts_available_voices: list[str] = ["vi-VN-HoaiMyNeural", "vi-VN-NamMinhNeural"]
narration_background_volume: float = 0.15   # âm lượng nhạc nền gốc khi chọn mode "keep_low"
```

## Cấu trúc file cần tạo

```
backend/app/
  tts/
    __init__.py
    edge_tts_synthesizer.py     # async, dùng edge_tts.Communicate
    tts_cache_repo.py             # get_or_synthesize(text, voice, rate_percent, db) -> (Path, duration)
    sync_adjuster.py                # sync_line() theo spec trên
    audio_muxer.py                    # build_narration_track(), mix_with_background()
  core/
    audio_probe.py                     # probe_audio_duration(path) -> float (ffprobe, tách khỏi media_probe
                                         #   vì không cần width/height/codec cho audio)
  services/
    tts_service.py
  tasks/
    tts_tasks.py
  api/
    tts.py                                # POST .../tts, POST .../tts/preview

backend/tests/unit/
  test_sync_adjuster.py           # 5 case theo 5 nhánh của thuật toán — QUAN TRỌNG NHẤT của Phase này
  test_audio_muxer_filter_build.py  # kiểm tra filter_complex adelay/amix sinh đúng, không assert audio thật
  test_tts_cache_repo.py             # cache hit/miss logic

backend/tests/integration/
  test_tts_sync_smoke.py              # @pytest.mark.smoke — full pipeline đoạn ngắn thật, đo lệch ms
```

## Chi tiết implementation

### 1. `app/core/audio_probe.py`

```python
def probe_audio_duration(path: Path) -> float:
    cmd = ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(path)]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr[-1000:])
    return float(json.loads(result.stdout)["format"]["duration"])
```

### 2. `app/tts/edge_tts_synthesizer.py`

```python
class EdgeTtsSynthesizer:
    name = "edge-tts"

    async def synthesize(self, text: str, voice: str, rate_percent: int, dest_path: Path) -> None:
        rate_str = f"{'+' if rate_percent >= 0 else ''}{rate_percent}%"
        communicate = edge_tts.Communicate(text, voice, rate=rate_str)
        await communicate.save(str(dest_path))

    def synthesize_sync(self, text: str, voice: str, rate_percent: int, dest_path: Path) -> None:
        asyncio.run(self.synthesize(text, voice, rate_percent, dest_path))
```
> Celery task chạy sync — dùng `synthesize_sync` (bọc `asyncio.run`). Đủ cho MVP, không cần đổi Celery sang async worker.

### 3. `app/tts/tts_cache_repo.py`

```python
def get_or_synthesize(text: str, voice: str, rate_percent: int, episode_id: int, line_index: int, db: Session) -> tuple[Path, float]:
    content_hash = hashlib.sha256(f"{text}|{voice}|{rate_percent}".encode()).hexdigest()
    cached = db.query(TtsCache).filter_by(content_hash=content_hash).first()
    if cached and Path(cached.file_path).exists():
        return Path(cached.file_path), cached.duration_seconds

    dest_path = get_episode_dir(episode_id) / "tts_lines" / f"line{line_index}_rate{rate_percent}.mp3"
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    EdgeTtsSynthesizer().synthesize_sync(text, voice, rate_percent, dest_path)
    duration = probe_audio_duration(dest_path)

    db.add(TtsCache(content_hash=content_hash, text=text, voice=voice, rate_percent=rate_percent,
                     file_path=str(dest_path), duration_seconds=duration))
    db.commit()
    return dest_path, duration
```

### 4. `app/tts/sync_adjuster.py`

```python
@dataclass
class LineSyncResult:
    index: int
    audio_path: Path
    actual_start: float          # có thể khác line.start_seconds nếu đã "mượn" slack (bước 8)
    duration_seconds: float
    applied_rate_percent: int
    applied_atempo_factor: float  # 1.0 nếu không cần atempo
    sync_warning: bool
    warning_detail: str | None

def sync_line(line: SrtLine, next_line: SrtLine | None, voice: str, episode_id: int, db: Session) -> LineSyncResult:
    target_duration = (line.end - line.start).total_seconds()
    path0, dur0 = get_or_synthesize(line.text, voice, 0, episode_id, line.index, db)
    ratio = target_duration / dur0

    if 1 - SYNC_OK_TOLERANCE <= ratio <= 1 + SYNC_OK_TOLERANCE:
        return LineSyncResult(line.index, path0, line.start.total_seconds(), dur0, 0, 1.0, False, None)

    rate_percent = int(max(-RATE_ADJUST_MAX_PERCENT, min(RATE_ADJUST_MAX_PERCENT, round((ratio - 1) * 100))))
    path1, dur1 = get_or_synthesize(line.text, voice, rate_percent, episode_id, line.index, db)
    ratio2 = target_duration / dur1

    if 1 - SYNC_OK_TOLERANCE <= ratio2 <= 1 + SYNC_OK_TOLERANCE:
        return LineSyncResult(line.index, path1, line.start.total_seconds(), dur1, rate_percent, 1.0, False, None)

    atempo_factor = dur1 / target_duration
    if 1 - ATEMPO_MAX_ADDITIONAL <= atempo_factor <= 1 + ATEMPO_MAX_ADDITIONAL:
        stretched_path = _apply_atempo(path1, atempo_factor, episode_id, line.index)
        return LineSyncResult(line.index, stretched_path, line.start.total_seconds(), target_duration,
                               rate_percent, atempo_factor, False, None)

    # bước 8: thử mượn slack dòng kế tiếp
    slack = (next_line.start - line.end).total_seconds() if next_line else 0.0
    if slack > 0:
        extended_target = target_duration + min(slack, dur1 - target_duration)
        atempo_factor_2 = dur1 / extended_target
        if 1 - ATEMPO_MAX_ADDITIONAL <= atempo_factor_2 <= 1 + ATEMPO_MAX_ADDITIONAL:
            stretched_path = _apply_atempo(path1, atempo_factor_2, episode_id, line.index)
            return LineSyncResult(line.index, stretched_path, line.start.total_seconds(), extended_target,
                                   rate_percent, atempo_factor_2, False, None)

    # bước 9: chấp nhận lệch, cảnh báo
    best_effort_atempo = max(1 - ATEMPO_MAX_ADDITIONAL, min(1 + ATEMPO_MAX_ADDITIONAL, atempo_factor))
    stretched_path = _apply_atempo(path1, best_effort_atempo, episode_id, line.index)
    resulting_duration = dur1 / best_effort_atempo
    diff_ms = round((resulting_duration - target_duration) * 1000)
    return LineSyncResult(line.index, stretched_path, line.start.total_seconds(), resulting_duration,
                           rate_percent, best_effort_atempo, True,
                           f"Lệch {diff_ms}ms so với khung gốc sau khi đã rate+atempo tối đa")
```
`_apply_atempo`: `ffmpeg -i <path1> -filter:a atempo=<factor> <dest>` — lưu ý ffmpeg `atempo` chỉ nhận `[0.5, 2.0]` mỗi filter instance; với `factor` trong `[0.85, 1.15]` (ngưỡng của ta) luôn nằm trong giới hạn này nên **không cần chain nhiều atempo**.

### 5. `app/tts/audio_muxer.py`

```python
def build_narration_track(sync_results: list[LineSyncResult], total_duration_seconds: float, dest_path: Path) -> Path:
    inputs, filter_parts = [], []
    for i, r in enumerate(sync_results):
        inputs += ["-i", str(r.audio_path)]
        delay_ms = int(r.actual_start * 1000)
        filter_parts.append(f"[{i}:a]adelay={delay_ms}|{delay_ms}[a{i}]")
    mix_inputs = "".join(f"[a{i}]" for i in range(len(sync_results)))
    n = len(sync_results)
    # amix chia biên độ theo SỐ INPUT bất kể có overlap hay không -> nhân bù volume={n} để không bị nhỏ tiếng
    filter_parts.append(
        f"{mix_inputs}amix=inputs={n}:duration=longest:dropout_transition=0,volume={n}[narration]"
    )
    cmd = [*inputs, "-filter_complex", ";".join(filter_parts), "-map", "[narration]",
           "-t", str(total_duration_seconds), str(dest_path)]
    run_ffmpeg(cmd, total_duration_seconds=total_duration_seconds)
    return dest_path


def mix_with_background(video_path: Path, narration_path: Path, mode: Literal["keep_low", "mute"], dest_path: Path):
    if mode == "mute":
        cmd = ["-i", str(video_path), "-i", str(narration_path),
               "-map", "0:v", "-map", "1:a", "-c:v", "copy", str(dest_path)]
    else:
        bg_volume = get_settings().narration_background_volume
        filter_complex = (f"[0:a]volume={bg_volume}[bg];"
                           f"[1:a][bg]amix=inputs=2:duration=first:dropout_transition=0[aout]")
        cmd = ["-i", str(video_path), "-i", str(narration_path), "-filter_complex", filter_complex,
               "-map", "0:v", "-map", "[aout]", "-c:v", "copy", str(dest_path)]
    run_ffmpeg(cmd, total_duration_seconds=probe_video_metadata(video_path).duration_seconds)
```

### 6. `app/services/tts_service.py`

> **Quyết định thiết kế**: Phase 6 chỉ tạo ra **track audio thuyết minh độc lập** (`narration.wav`), lưu dưới `AssetType.NARRATION_AUDIO`. Việc **ghép** track này với video (blur/burn từ Phase 4/5) + xử lý audio nền gốc (`mix_with_background`) là trách nhiệm của **Phase 7 (Exporter)** — vì đó là bước "lắp ráp cuối cùng" cần biết chọn video nào (BURNED_VIDEO ưu tiên, fallback BLURRED_VIDEO, fallback RAW_VIDEO) và cấu hình export (codec/bitrate). Tách vậy để `narration.wav` có thể tái sử dụng độc lập (re-export nhiều lần với config khác nhau mà không phải chạy lại TTS/sync tốn phí).

```python
def generate_narration(episode_id: int, vi_track_id: int, voice: str, job_id: int, db: Session):
    lines = parse_srt_to_lines(db.get(SubtitleTrack, vi_track_id).file_path)
    sync_results = []
    for i, line in enumerate(lines):
        next_line = lines[i + 1] if i + 1 < len(lines) else None
        result = sync_line(line, next_line, voice, episode_id, db)
        sync_results.append(result)
        _update_job_progress(db, job_id, (i + 1) / len(lines) * 90)

    warnings = [r for r in sync_results if r.sync_warning]
    total_duration = probe_video_metadata(_get_raw_video_path(db, episode_id)).duration_seconds
    narration_path = build_narration_track(sync_results, total_duration, get_episode_dir(episode_id) / "narration.wav")

    db.add(AssetFile(episode_id=episode_id, asset_type=AssetType.NARRATION_AUDIO, file_path=str(narration_path),
                      metadata_json={"warnings_count": len(warnings),
                                     "warning_lines": [{"index": r.index, "detail": r.warning_detail} for r in warnings]}))
    # Job.status = SUCCESS (warnings không phải lỗi cứng), progress_percent = 100
```
`mix_with_background()` (đã viết ở mục 5 trên) vẫn định nghĩa trong `app/tts/audio_muxer.py` — **được gọi từ Phase 7's `exporter.py`**, không gọi ở đây.

### 7. API

```
POST /episodes/{id}/tts               {vi_track_id: int, voice: str}
                                       -> Job(job_type=TTS), enqueue, trả {job_id}
POST /episodes/{id}/tts/preview        {line_index: int, voice: str}
                                       -> generate 1 dòng qua get_or_synthesize(rate_percent=0), trả audio file
                                          (StreamingResponse audio/mpeg) — KHÔNG tạo Job, đồng bộ luôn (nhanh)
```

## Frontend

> Xem `docs/frontend-conventions.md` trước — quy ước UI/API-client/testing dùng chung cho mọi Phase. Mục này chỉ mô tả phần riêng của Phase 6.

- **`frontend/src/api/tts.ts`** — hàm `generateTts(episodeId, {vi_track_id, voice})` (POST `.../tts` → `{job_id}`), `previewTtsLine(episodeId, {line_index, voice})` (POST `.../tts/preview` → trả blob audio/mpeg, dùng `URL.createObjectURL` để phát).
- UI chọn voice (select danh sách voice edge-tts hỗ trợ tiếng Việt) + nút "Generate" gọi `generateTts`, theo dõi qua `JobProgress` (tái dùng) — khi terminal, invalidate query episode để hiển thị `narration.wav`/asset kết quả.
- Nút "Preview" theo từng dòng: gọi `previewTtsLine`, phát bằng thẻ `<audio controls>` có sẵn của trình duyệt (không cần thư viện audio thêm) — không qua Job/WS vì đồng bộ, nhanh.

## Test cần viết

**`tests/unit/test_sync_adjuster.py`** — quan trọng nhất Phase này, mock `get_or_synthesize` (trả `(fake_path, fake_duration)` theo kịch bản) và mock `_apply_atempo` (trả path giả, không chạy ffmpeg thật):
- Case A: `dur0` khớp `target_duration` trong ngưỡng 3% → `applied_rate_percent == 0`, `applied_atempo_factor == 1.0`, `sync_warning is False`. Assert `get_or_synthesize` chỉ gọi **1 lần**.
- Case B: `dur0` lệch 15% nhưng sau rate-adjust (`dur1`) khớp trong ngưỡng 3% → `sync_warning is False`, `applied_rate_percent != 0`. Assert gọi `get_or_synthesize` đúng **2 lần** (rate=0 rồi rate=X).
- Case C: sau rate-adjust vẫn lệch nhưng `atempo_factor` trong `[0.85, 1.15]` → `_apply_atempo` được gọi đúng 1 lần với factor đúng công thức `dur1/target_duration`, `sync_warning is False`.
- Case D: lệch quá cả rate+atempo, **có** `next_line` với đủ slack → assert dùng nhánh "mượn slack" (`actual_start` không đổi nhưng `duration_seconds` trả về gần với `extended_target` đã tính), `sync_warning is False`.
- Case E: lệch quá cả rate+atempo, **không** đủ slack (hoặc `next_line=None`) → `sync_warning is True`, `warning_detail` chứa số ms lệch là 1 số hợp lý (assert bằng regex `\d+ms` có trong string).
- Test riêng công thức: cho `target=5.0, dur1=6.0` → assert `atempo_factor` tính ra đúng `6.0/5.0=1.2` (nằm ngoài `ATEMPO_MAX_ADDITIONAL=0.15` → phải rơi vào nhánh slack/warning, không phải nhánh atempo đơn thuần) — bắt lỗi range-check sai dấu (`<=` vs `<`).

**`tests/unit/test_audio_muxer_filter_build.py`**
- Với 3 `LineSyncResult` giả (không cần file audio thật, có thể tách phần build filter_complex string ra khỏi phần chạy `run_ffmpeg` để test string thuần, giống cách làm `blur_filter_builder` ở Phase 4) → assert filter chứa đúng `adelay={ms}|{ms}` cho từng dòng theo đúng `actual_start`, có `volume={n}` sau `amix` (bắt lỗi quên nhân bù volume).

**`tests/unit/test_tts_cache_repo.py`**
- Gọi `get_or_synthesize` 2 lần với cùng `(text, voice, rate_percent)` → lần 2 **không gọi** `EdgeTtsSynthesizer.synthesize_sync` (mock, assert `call_count == 1` sau 2 lần gọi hàm).
- Đổi `rate_percent` → cache miss, gọi synthesize lần nữa (`content_hash` khác).

**`tests/integration/test_tts_sync_smoke.py`** (`@pytest.mark.smoke`, gọi edge-tts thật — miễn phí, không cần API key, nhưng cần mạng)
- Lấy 10-15 dòng `.srt` Việt ngắn mẫu (`backend/tests/fixtures/tts_sample_vi.srt` — tự soạn tay, câu ngắn/dài trộn lẫn để test đủ nhánh) → chạy full `generate_narration` thật (chỉ tạo `narration.wav`, không cần video để test phần này).
- Với từng dòng KHÔNG có `sync_warning`: đo lại duration audio thật trong `narration.wav` tại đúng offset `actual_start` (dùng `ffprobe`/cắt đoạn rồi đo) → assert lệch so với khung gốc **trong ±200ms**.
- In ra log danh sách dòng có `sync_warning=True` để review tay (không assert cứng vì phụ thuộc nội dung câu mẫu).

## Lệnh verify khi xong

```bash
cd backend
./.venv/Scripts/python.exe -m alembic upgrade head
./.venv/Scripts/python.exe -m pytest -v
./.venv/Scripts/python.exe -m pytest -v -m smoke
cd ../frontend
npm test -- --run       # toàn bộ vitest FE phải pass
npm run build             # build production, TypeScript strict phải sạch
```

## Definition của Done

- [ ] `test_sync_adjuster.py` cover đủ 5 case (A-E) + test riêng công thức atempo, pass.
- [ ] Smoke test full pipeline đo lệch thật trong ±200ms cho các dòng không warning.
- [ ] Nghe thử thủ công `narration.wav` + video mixed — giọng đọc không bị "robot hoá" quá mức ở các dòng có atempo (nghe bằng tai, ghi nhận chủ quan vào báo cáo).
- [ ] Đã thực nghiệm và ghi lại vào code comment/CHANGELOG: `edge-tts` `rate=X%` thực tế làm audio ngắn/dài đi bao nhiêu % so với X (map ratio→rate% có tuyến tính đủ tốt không, hay cần hiệu chỉnh hệ số) — đây là câu hỏi mở đã ghi trong `PLAN.md`.
- [ ] Frontend: `npm test -- --run` + `npm run build` pass thật; nút Generate theo dõi qua `JobProgress`, Preview phát audio đúng dòng đã chọn.
- [ ] `CHANGELOG.md` + `docs/README.md` cập nhật.

## Nhật ký triển khai thực tế

_(Cập nhật liên tục trong lúc code — mỗi dòng: ngày + việc đã làm/quyết định đáng chú ý. Không dồn đến cuối Phase mới ghi.)_

- (chưa có)

## Vấn đề tồn đọng / Sai khác so với plan

_(Bug chưa fix, thiếu fixture/dependency cần tự chuẩn bị, giả định chưa xác nhận (đánh dấu ⚠️ GIẢ ĐỊNH), rủi ro phát hiện thêm ngoài dự kiến, đề xuất cho Phase sau. Đặc biệt: kết quả thực nghiệm map `ratio`→`rate%` của edge-tts — xem "Câu hỏi còn mở" trong `PLAN.md` — ghi kết quả cụ thể vào đây khi có.)_

- (chưa có)
