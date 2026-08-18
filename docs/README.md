# Docs — Implementation Plans theo Phase

Thư mục này chứa plan implementation **chi tiết, tự đầy đủ ngữ cảnh** cho từng Phase, để có thể mở một session Claude Code mới (không có lịch sử conversation cũ) và tiếp tục code ngay.

**Cách dùng khi bắt đầu 1 Phase mới ở session/máy khác:**
1. Đọc [`../CLAUDE.md`](../CLAUDE.md) trước tiên — quy tắc bắt buộc (không tự suy đoán yêu cầu, cập nhật doc khi thực tế khác plan, ghi nhật ký liên tục, không báo "xong" khi chưa verify thật...). File này tự động load mỗi session, nhưng đọc lại kỹ trước khi bắt đầu Phase mới.
2. Đọc [`../PLAN.md`](../PLAN.md) mục 0-3 để nắm tech stack + data model tổng quan (không cần đọc phần chi tiết từng Phase trong đó nữa — đã chuyển hết vào đây).
3. Đọc file `phase-N-*.md` tương ứng **toàn bộ**, kể cả 2 mục cuối "Nhật ký triển khai thực tế" / "Vấn đề tồn đọng" nếu đã có nội dung (Phase có thể đã làm dở ở session trước).
4. Đọc [`../CHANGELOG.md`](../CHANGELOG.md) để biết Phase nào đã xong.
5. Chạy lệnh "Verify trước khi bắt đầu" ở đầu mỗi file phase để chắc chắn Phase trước đó vẫn pass trên máy hiện tại.

**Nguyên tắc bắt buộc** (chi tiết đầy đủ ở [`../CLAUDE.md`](../CLAUDE.md), tóm tắt lại đây):
- Không tự suy đoán khi yêu cầu chưa rõ — hỏi người dùng, hoặc ghi rõ `⚠️ GIẢ ĐỊNH — CẦN XÁC NHẬN` vào phase doc nếu không thể hỏi ngay.
- Thực tế khác plan → sửa lại chính `docs/phase-N-*.md`, không chỉ sửa code ngầm.
- Ghi "Nhật ký triển khai thực tế" liên tục trong lúc code, không dồn đến cuối Phase.
- Chỉ chuyển Phase tiếp theo khi Phase hiện tại có test đầy đủ và **pass thật** (chạy lệnh thật, không suy đoán).
- Mỗi Phase xong phải cập nhật `CHANGELOG.md` + tick checklist "Definition of Done" ở cuối file phase tương ứng.
- **Một Phase chỉ tính là Done khi cả backend lẫn frontend tương ứng đã implement + test pass thật** (không chỉ backend) — áp dụng từ Phase 1 trở đi. Quy ước UI/API-client/testing dùng chung cho frontend: xem [`frontend-conventions.md`](./frontend-conventions.md).
- Test gọi API/service ngoài tốn phí → đánh dấu `@pytest.mark.smoke`, không chạy mặc định trong CI.
- Báo cáo/comment quan trọng bằng tiếng Việt, code/tên biến bằng tiếng Anh.

## Danh sách Phase

| Phase | File | Trạng thái |
|---|---|---|
| 0 — Setup & Kiến trúc | [`phase-0-setup.md`](./phase-0-setup.md) | ✅ Done |
| 1 — Download video | [`phase-1-download.md`](./phase-1-download.md) | ✅ Done (Douyin smoke test còn tồn đọng — cần cookie thật, xem "Vấn đề tồn đọng") |
| 2 — Speech-to-Text | [`phase-2-stt.md`](./phase-2-stt.md) | ✅ Done (smoke test WER còn tồn đọng — cần fixture audio thật, xem "Vấn đề tồn đọng") |
| 3 — Dịch SRT | [`phase-3-translation.md`](./phase-3-translation.md) | ✅ Done (smoke test dịch thật đã verify PASS qua gateway thật của user) |
| 4 — Blur editor | [`phase-4-blur-editor.md`](./phase-4-blur-editor.md) | ✅ Done (verify render thật qua API+worker+ffmpeg PASS; test click-through UI qua browser thật còn tồn đọng — không có browser tool, xem "Vấn đề tồn đọng") |
| 5 — Burn Vietsub | [`phase-5-subtitle-burn.md`](./phase-5-subtitle-burn.md) | ✅ Done hoàn toàn (font bundle + integration test render thật + test tay burn video đã verify PASS) |
| 6 — TTS + đồng bộ | [`phase-6-tts-sync.md`](./phase-6-tts-sync.md) | ✅ Done (BE+FE+smoke test edge-tts thật PASS, drift 0ms sau khi fix bug ngược dấu rate; nghe thử `narration.wav` thủ công còn tồn đọng — môi trường headless không phát audio, cần người dùng xác nhận) |
| 7 — Export + Content | [`phase-7-export-content.md`](./phase-7-export-content.md) | ✅ Done (BE+FE+smoke test export thật PASS; test tay 2 tập cùng series qua API thật còn tồn đọng — tốn phí LLM thật, người dùng chọn bỏ qua, xem "Vấn đề tồn đọng") |
| 8 — Hardening & E2E | [`phase-8-hardening-e2e.md`](./phase-8-hardening-e2e.md) | ✅ Core done (E2E pipeline thực tế PASS với BV1nhMD6YENp; Playwright/docs chưa viết — user chọn bỏ qua) |

> Cập nhật cột Trạng thái + `CHANGELOG.md` mỗi khi xong 1 Phase.
