# PROMPT CHO CLAUDE CODE — Video Localization App (Douyin/Bilibili → Vietsub + Thuyết minh)

Dán toàn bộ nội dung dưới đây vào Claude Code (trong thư mục project trống) để bắt đầu.

---

## 0. BỐI CẢNH & MỤC TIÊU

Tôi cần bạn (Claude Code) đóng vai **Tech Lead + Full-stack Engineer**, lên **kế hoạch triển khai theo từng Phase rõ ràng**, sau đó **implement từng Phase một**, và **chỉ chuyển sang Phase tiếp theo khi Phase hiện tại đã có bộ test đầy đủ và pass**.

Đây là app chạy **local trên máy người dùng** (không phải SaaS nhiều khách hàng dùng chung), vì cần tích hợp với công cụ transcribe cài sẵn trên máy. Kiến trúc đề xuất: backend (Python — vì hệ sinh thái AI/video mạnh nhất) + frontend web UI (React) chạy trên `localhost`, giao tiếp qua REST API + WebSocket (để báo tiến độ job dài).

Người dùng cuối là đội sản xuất nội dung: lấy video từ Douyin/Bilibili → chuyển thành video Vietsub + thuyết minh tiếng Việt, kèm content (title/description) và prompt ảnh thumbnail, sẵn sàng đăng YouTube/TikTok cho khán giả Việt.

### Yêu cầu chức năng (tóm tắt từ khách hàng)
1. Dán link Douyin/Bilibili → tải video chất lượng cao nhất có thể.
2. Speech-to-text video vừa tải → xuất file `.srt` (tiếng Trung), độ chính xác cao (dùng model tương đương `large-v3-turbo`).
3. Dịch `.srt` tiếng Trung → tiếng Việt qua API (OpenRouter hoặc API key bất kỳ), có prompt dịch được tối ưu để bản dịch tự nhiên, đúng ngữ cảnh, phù hợp người xem Việt (không dịch máy móc/word-by-word).
4. Editor video đơn giản kiểu CapCut/Adobe nhưng **chỉ có hiệu ứng blur** (blur vùng chọn, theo thời gian, có thể track/di chuyển vùng blur).
5. Burn Vietsub vào video từ file `.srt` tiếng Việt: tùy chỉnh vị trí khung chữ, cỡ chữ, font, màu, viền, background — tương tự tính năng thêm text của CapCut.
6. Text-to-Speech từ `.srt` tiếng Việt → thuyết minh, đồng bộ khớp timestamp với video gốc (xử lý lệch tốc độ nói Việt-Trung).
7. Xuất video hoàn chỉnh + tự động soạn: title, description, và **prompt tạo ảnh thumbnail** cho AI (DALL-E/GPT-image/Midjourney...). Nếu nhiều tập cùng 1 series/phim → giữ nguyên 1 style/bố cục thumbnail, chỉ thay số tập.

### Ràng buộc & lưu ý kỹ thuật quan trọng (bạn PHẢI xử lý trong plan)
- **Pháp lý/bản quyền**: đây là công cụ nội bộ, không phải dịch vụ public phát tán nội dung vi phạm bản quyền. Không cần xây cơ chế bypass DRM; chỉ tải video public thông thường (giống chức năng của `yt-dlp`).
- **Transcribe**: ưu tiên tích hợp trực tiếp `faster-whisper` hoặc `whisper.cpp` với model `large-v3-turbo` ngay trong backend (tự động hóa toàn pipeline, không phụ thuộc thao tác tay trên app Buzz). Vẫn giữ tùy chọn "import .srt có sẵn" cho trường hợp người dùng muốn tự transcribe bằng Buzz rồi đưa file vào.
- **Đồng bộ TTS**: đây là phần khó nhất. Cần chiến lược cụ thể (xem Phase 6), không chỉ nói chung chung "đồng bộ".
- **Xử lý job dài** (download, transcribe, dịch, render, TTS): phải chạy async/background queue, có tiến độ (%) hiển thị real-time, resumable/retry khi lỗi giữa chừng, không block UI.
- **Idempotency & chi phí API**: dịch thuật + TTS + tạo ảnh đều tốn phí API → cache kết quả, cho phép re-run từng bước riêng lẻ (không phải chạy lại từ đầu mỗi lần sửa).

---

## 1. TECH STACK ĐỀ XUẤT (bạn có thể điều chỉnh nếu có lý do tốt hơn, nhưng giải thích rõ)

- **Backend**: Python 3.11+, FastAPI, Celery hoặc RQ (job queue) + Redis, SQLite/PostgreSQL (lưu project/job state).
- **Download**:
  - Dùng `yt-dlp` làm lớp download chung mặc định.
  - **Bilibili**: ưu tiên `nilaoda/BBDown` (CLI .NET, chọn chất lượng tối đa qua `-q "8K 超高清, 1080P 高码率, HDR"`, chọn codec ưu tiên `-e "hevc,av1,avc"`) vì kiểm soát chất lượng tốt hơn `yt-dlp` với Bilibili.
  - **Douyin**: `yt-dlp` hay lỗi với Douyin do API/cookie thay đổi liên tục → cần cơ chế **fallback**: thử `yt-dlp` trước, nếu lỗi thì fallback sang `jiji262/douyin-downloader` (Python, auto chọn bitrate cao nhất, tự bỏ watermark) hoặc `Evil0ctal/Douyin_TikTok_Download_API` (FastAPI async, deploy như microservice nội bộ).
  - Kiến trúc module download phải theo dạng **strategy pattern** (1 interface chung, nhiều implementation theo site + theo fallback), vì các tool bên thứ 3 này dễ gãy khi Douyin/Bilibili đổi API — cần dễ thay thế mà không đụng code các phase sau.
- **Video/Audio processing**: `ffmpeg` (qua `ffmpeg-python` hoặc subprocess trực tiếp), `MoviePy` cho các thao tác blur ở mức đơn giản/dễ đọc code.
- **Speech-to-text**: `faster-whisper` (model `large-v3-turbo`, CTranslate2-based, nhanh hơn Whisper gốc nhiều lần), fallback CPU dùng `whisper.cpp`. Cân nhắc thêm `stable-ts` (wrapper cải thiện độ chính xác timestamp — vốn là điểm yếu thường gặp của Whisper).
- **Xử lý file SRT/ASS**: `srt` hoặc `pysrt` để parse/ghi SRT; **`pysubs2`** để chuyển sang `.ass` và style hóa (font/size/màu/vị trí) — SRT thuần không style được đẹp như CapCut, nên Phase 5 nên render qua `.ass`.
- **Dịch thuật**: gọi API qua OpenRouter bằng `openai` python SDK (chỉ đổi `base_url`, tương thích OpenAI SDK sẵn), cho phép người dùng nhập API key + chọn model.
- **TTS tiếng Việt**:
  - Mặc định/MVP: **`edge-tts`** (miễn phí, giọng Việt tự nhiên như `vi-VN-HoaiMyNeural`, `vi-VN-NamMinhNeural`, hỗ trợ chỉnh `rate` theo từng câu — rất hợp cho thuật toán đồng bộ ở Phase 6).
  - Tùy chọn nâng cao (cho khách muốn chất lượng cao hơn): ElevenLabs API hoặc FPT.AI TTS.
  - Công cụ hỗ trợ đồng bộ: `pyrubberband` hoặc ffmpeg filter `atempo` (time-stretch không đổi pitch); tham khảo logic của **`ffsubsync`** (tool tự động căn audio-subtitle) cho thuật toán căn chỉnh.
- **Tạo prompt ảnh thumbnail**: gọi LLM (qua OpenRouter) sinh prompt text; việc tạo ảnh thật có thể để người dùng tự paste prompt vào ChatGPT/Midjourney (MVP), hoặc tích hợp OpenAI Images API ở phase sau.
- **Frontend**: React + TypeScript, Vite, TailwindCSS. Video editor dùng Canvas/WebGL cho preview blur, `fabric.js` để vẽ/kéo vùng blur, hoặc `remotion` nếu muốn preview render sát với kết quả thật.
- **Testing**: `pytest` + `pytest-asyncio` (backend, unit + integration), `Playwright` (E2E, có thể chụp frame để verify blur/subtitle trực quan), `vitest`/`React Testing Library` (frontend unit). Dùng `ffmpeg-python` trong test để probe output (duration, resolution, số audio track).

> ⚠️ **Lưu ý pháp lý cần đưa vào `USER_GUIDE.md`**: các tool download Douyin/Bilibili bên thứ 3 nêu trên đều ghi rõ chỉ dùng cho mục đích học tập/cá nhân, người dùng tự chịu trách nhiệm về bản quyền nội dung tải về.

---

## 2. YÊU CẦU BẮT BUỘC VỀ QUY TRÌNH LÀM VIỆC

1. **Trước khi code**: viết ra `PLAN.md` chia rõ Phase (dùng khung Phase ở mục 3 bên dưới làm gốc, được phép chia nhỏ hơn nếu hợp lý), với:
   - Mục tiêu của từng Phase
   - Deliverables cụ thể
   - Acceptance criteria (đo được, có thể test)
   - Rủi ro/kỹ thuật khó của Phase đó và hướng giải quyết
2. **Sau khi xong plan**: hỏi tôi xác nhận trước khi bắt đầu code Phase 1 (trừ khi tôi đã nói "cứ code luôn").
3. **Mỗi Phase phải có**:
   - Code hoàn chỉnh, chạy được độc lập (có thể demo qua CLI/API/UI tối thiểu)
   - Unit test cho logic core
   - Integration test cho phần gọi external service/API/binary (dùng mock cho external API để test không tốn phí thật, nhưng có ít nhất 1 test "smoke test" gọi thật, đánh dấu rõ để chạy riêng)
   - Cập nhật `README.md`/`CHANGELOG.md`
   - Báo cáo ngắn: đã làm gì, test kết quả ra sao, còn gì cần lưu ý trước khi qua Phase sau
4. **Trước khi bàn giao khách hàng (cuối dự án)**: chạy full test suite + viết `TESTING.md` hướng dẫn QA thủ công (checklist) cho các phần khó tự động hóa 100% (VD: đánh giá chất lượng bản dịch, chất lượng giọng đọc, độ khớp Vietsub).
5. Giao tiếp bằng tiếng Việt trong các báo cáo/comment quan trọng cho tôi, code/tên biến vẫn dùng tiếng Anh chuẩn convention.

---

## 3. CHIA PHASE

### Phase 0 — Setup & Kiến trúc
- Khởi tạo repo, cấu trúc thư mục backend/frontend, docker-compose (Redis, DB) nếu cần.
- Thiết lập CI cơ bản (chạy test tự động).
- Thiết kế schema dữ liệu: `Project`, `Episode` (cho trường hợp nhiều tập cùng series), `Job`, `SubtitleTrack`, `AssetFile`.
- Test: pipeline CI chạy được, app khởi động được (health check endpoint).

### Phase 1 — Module Download video
- Input: link Douyin hoặc Bilibili.
- Detect nguồn (Douyin/Bilibili), validate link.
- Implement theo **strategy pattern**: 1 interface `VideoDownloader` chung, nhiều adapter cụ thể:
  - `Bilibili`: adapter dùng `BBDown` (ưu tiên chọn chất lượng cao nhất qua flag `-q`, codec ưu tiên qua `-e`), fallback `yt-dlp` nếu `BBDown` lỗi/không có sẵn binary.
  - `Douyin`: adapter thử `yt-dlp` trước → nếu lỗi (parse JSON fail, cookie hết hạn...) → tự động fallback sang `douyin-downloader` (jiji262) → nếu vẫn lỗi, fallback tiếp `Douyin_TikTok_Download_API` (chạy như service nội bộ riêng, gọi qua HTTP).
  - Log rõ adapter nào đã dùng thành công, để dễ debug khi 1 trong các tool bên thứ 3 bị Douyin/Bilibili chặn/đổi API.
- Cho phép cấu hình cookie (Douyin thường cần cookie đăng nhập để tải chất lượng cao) — lưu cookie an toàn, không log ra console.
- Lưu kèm metadata (title gốc, duration, resolution, nguồn/adapter đã dùng).
- Xử lý lỗi: link private/die, rate limit, geo-block, tất cả adapter đều fail (báo lỗi rõ ràng cho người dùng, không silent fail).
- Hiển thị tiến độ tải theo %.
- Test: unit test parser/validator link + logic chọn/fallback adapter (mock từng adapter fail/success để test đúng thứ tự fallback); integration test tải thử video công khai thật (Douyin qua ít nhất 2 adapter, Bilibili qua BBDown), assert file tồn tại + đúng định dạng + resolution như kỳ vọng.

### Phase 2 — Speech-to-Text (Trung → SRT)
- Tích hợp `faster-whisper` model `large-v3-turbo`, transcribe ra `.srt` chuẩn (timestamp đúng format).
- Cân nhắc dùng `stable-ts` (wrapper quanh Whisper) để cải thiện độ chính xác timestamp — điểm yếu phổ biến của Whisper gốc, ảnh hưởng trực tiếp tới chất lượng đồng bộ ở Phase 5/6.
- Cho phép chọn: transcribe tự động, hoặc import `.srt` có sẵn (từ Buzz hoặc nguồn khác).
- Tối ưu: chạy GPU nếu có, fallback `whisper.cpp` cho máy chỉ có CPU.
- Test: transcribe 1 đoạn audio mẫu tiếng Trung đã biết trước nội dung, assert độ chính xác chấp nhận được (WER dưới ngưỡng) + format `.srt` hợp lệ (parse lại được bằng `srt`/`pysrt`).

### Phase 3 — Dịch SRT (Trung → Việt) qua LLM API
- Dùng `srt`/`pysrt` để parse file gốc, `openai` python SDK trỏ `base_url` sang OpenRouter (tương thích sẵn, không cần SDK riêng) để gọi LLM dịch, người dùng tự nhập API key + chọn model.
- **Prompt dịch cần tối ưu**: giữ giọng văn phù hợp thể loại (phim ngôn tình, hài, hành động... — cho phép chọn "tone" khi dịch), giữ đúng nghĩa nhưng thoát ý tự nhiên, xử lý đúng tên riêng (giữ nguyên hoặc phiên âm theo config), giữ độ dài câu tương đối gần bản gốc (hỗ trợ bước TTS sau này), không dịch từng câu tách rời mất ngữ cảnh (gửi kèm câu trước/sau làm context nhưng chỉ trả về câu cần dịch — dùng batching hợp lý theo giới hạn token).
- Giữ nguyên timestamp gốc, chỉ thay nội dung text.
- Cho phép review/sửa tay bản dịch trước khi qua bước sau (edit từng dòng trên UI).
- Test: unit test parser SRT (giữ đúng timestamp/index sau khi dịch); integration test dịch 1 file mẫu, review chất lượng bằng snapshot test + 1 test gọi API thật (đánh dấu riêng).

### Phase 4 — Video Editor: hiệu ứng Blur
- UI dạng timeline giống CapCut: chọn vùng cần blur trên khung hình (rectangle, có thể resize/di chuyển), chọn khoảng thời gian áp dụng, có thể tạo nhiều vùng blur, hỗ trợ keyframe di chuyển vùng blur theo thời gian (đơn giản: linear interpolation giữa các keyframe).
- Frontend: dùng `fabric.js` để vẽ/resize/kéo vùng blur trên canvas theo timeline.
- Preview real-time (hoặc near real-time) trên canvas.
- Render: dùng `ffmpeg-python` (filter `boxblur`/`gblur` kết hợp `overlay`/`crop`) áp theo tọa độ và thời gian đã chọn cho video dài; có thể dùng `MoviePy` cho phần logic đơn giản/dễ đọc nếu không cần tối ưu hiệu năng cao.
- Test: unit test tính toán tọa độ/keyframe interpolation; integration test render 1 clip ngắn có blur, assert output video có đúng số vùng blur tại đúng thời điểm (kiểm tra bằng lấy frame mẫu + so sánh mức độ blur, hoặc kiểm tra ffmpeg filter graph sinh ra đúng).

### Phase 5 — Burn Vietsub vào video
- Đọc `.srt` tiếng Việt (đã dịch/đã sửa ở Phase 3), dùng **`pysubs2`** để convert sang `.ass` và style hóa (SRT thuần không style đẹp/chi tiết được như CapCut, `.ass` mới hỗ trợ đầy đủ font/size/màu/vị trí/viền), sau đó burn vào video bằng ffmpeg filter `ass`/`subtitles`.
- Tùy chọn UI: vị trí khung chữ (top/bottom/custom), font, cỡ chữ, màu chữ, màu/độ mờ nền, viền chữ, căn lề, số dòng tối đa mỗi khung.
- Đảm bảo xử lý câu dài tự động xuống dòng hợp lý (không tràn khung hình).
- Test: render thử với nhiều config vị trí/cỡ chữ khác nhau, assert video output tồn tại, đúng duration, không lỗi encode; kiểm tra style áp dụng đúng (parse lại file `.ass` đã generate bằng `pysubs2` để so khớp config).

### Phase 6 — Text-to-Speech thuyết minh + đồng bộ timestamp (Phase khó nhất — cần chiến lược rõ)
- Sinh audio thuyết minh từng dòng từ `.srt` tiếng Việt bằng **`edge-tts`** (mặc định/MVP — miễn phí, giọng Việt tự nhiên `vi-VN-HoaiMyNeural`/`vi-VN-NamMinhNeural`, hỗ trợ chỉnh `rate` per-request), thiết kế interface để dễ thay bằng ElevenLabs/FPT.AI TTS sau này nếu khách cần chất lượng cao hơn.
- **Chiến lược đồng bộ đề xuất** (bạn hãy đánh giá và chọn/đề xuất cách tốt nhất, giải thích trade-off trong `PLAN.md`):
  1. Tính duration mỗi dòng TTS sinh ra, so với duration khung sub gốc.
  2. Nếu audio TTS dài hơn khung thời gian cho phép: ưu tiên giảm tốc đọc qua tham số `rate` của `edge-tts` (điều chỉnh trước khi generate, giữ giọng tự nhiên hơn là stretch sau); nếu vẫn không đủ, dùng time-stretch (`pyrubberband` hoặc ffmpeg filter `atempo`) để nén nhẹ mà không đổi pitch, ưu tiên giữ trong ngưỡng tự nhiên (VD tối đa co giãn 10-15%). Có thể tham khảo logic căn chỉnh audio-subtitle của `ffsubsync` khi thiết kế thuật toán này.
  3. Nếu vẫn không vừa: cho phép giãn nhẹ khung thời gian của dòng đó (đẩy sang dòng kế nếu còn khoảng trống), hoặc rút gọn văn bản dịch (câu ngắn hơn) — cần cờ cảnh báo cho người dùng review tay các dòng bị lệch nhiều.
  4. Ghép toàn bộ audio theo timeline gốc, chèn khoảng lặng đúng chỗ giữa các dòng.
- Cho phép chọn giọng đọc (nam/nữ/miền), preview từng dòng trước khi ghép full.
- Trộn audio thuyết minh với audio nền gốc (option: giữ nhạc nền/tiếng động gốc ở volume thấp, hoặc tắt hẳn audio gốc).
- Test: unit test thuật toán tính toán/điều chỉnh timing; integration test full pipeline 1 đoạn ngắn, assert tổng duration audio thuyết minh khớp video trong ngưỡng sai số cho phép (VD ±200ms mỗi dòng, đo bằng cách phân tích lại audio output).

### Phase 7 — Xuất video hoàn chỉnh + sinh Content
- Ghép: video gốc (đã blur) + Vietsub burned-in + audio thuyết minh → export file final (chọn codec/bitrate/resolution).
- Sinh title + description bằng LLM dựa trên nội dung video (dùng bản dịch SRT làm ngữ cảnh) + thông tin thể loại/series do người dùng nhập.
- Sinh prompt ảnh thumbnail: 
  - Nếu là **tập đầu của 1 series mới**: LLM đề xuất 1 "thumbnail template" (bố cục, màu sắc, phong cách, vị trí đặt số tập) dựa trên chủ đề phim.
  - Nếu là **tập tiếp theo cùng series**: tái sử dụng chính template đã lưu của series đó, chỉ thay đổi số tập/chi tiết nhỏ trong prompt — không tạo lại từ đầu.
  - Lưu template theo `Project`/series trong DB để dùng lại cho các tập sau.
- Test: integration test full export pipeline trên 1 project mẫu ngắn (vài giây) đi từ đầu đến cuối end-to-end; test riêng cơ chế "reuse template" cho tập 2 trở đi (assert prompt sinh ra giữ nguyên style, chỉ khác số tập).

### Phase 8 — Hardening, E2E Testing & Bàn giao
- Viết bộ E2E test (Playwright) mô phỏng luồng thật: dán link → qua từng bước → export.
- Test lỗi/edge case: link die, API key sai/hết quota, video quá dài, mất mạng giữa chừng, font không hỗ trợ tiếng Việt có dấu, ký tự đặc biệt trong tên file.
- Kiểm tra hiệu năng với video dài thật (không chỉ clip test ngắn).
- Viết `TESTING.md` (checklist QA thủ công) + `USER_GUIDE.md` (hướng dẫn sử dụng cho khách hàng) + `DEPLOYMENT.md` (cách cài đặt trên máy khách, dependencies: ffmpeg, Python, model whisper, v.v.).
- Review bảo mật cơ bản: API key không log ra console/file, không commit vào git.

---

## 4. OUTPUT MONG MUỐN NGAY BÂY GIỜ

1. Đọc kỹ toàn bộ yêu cầu trên.
2. Hỏi tôi bất kỳ câu hỏi làm rõ nào thực sự cần thiết trước khi lên plan (nếu có).
3. Viết `PLAN.md` chi tiết theo đúng khung Phase ở mục 3.
4. Dừng lại chờ tôi duyệt plan trước khi bắt đầu code Phase 1.
