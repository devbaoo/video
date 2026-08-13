# CLAUDE.md — Quy tắc làm việc cho project này

File này được đọc tự động ở đầu mỗi session. Đọc xong file này trước, rồi mới đọc `PLAN.md` + file `docs/phase-N-*.md` của Phase đang làm.

## Bối cảnh dự án

Video Localization App — xem [`PLAN.md`](./PLAN.md) (kiến trúc, tech stack, data model) và [`docs/README.md`](./docs/README.md) (index + trạng thái từng Phase). Plan implementation chi tiết từng Phase nằm trong `docs/phase-N-*.md`, mỗi file tự đầy đủ ngữ cảnh.

## Quy tắc bắt buộc — đọc trước khi code bất kỳ dòng nào

### 1. Không tự suy đoán khi yêu cầu chưa rõ

Nếu `PLAN.md`/`docs/phase-N-*.md` mơ hồ, thiếu, hoặc mâu thuẫn với thực tế code/thư viện/API bên thứ 3 → **DỪNG lại, hỏi người dùng** (dùng `AskUserQuestion` nếu đang tương tác trực tiếp) thay vì tự chọn 1 hướng rồi code tiếp. Đây là nguyên nhân phổ biến nhất gây "làm mò sai yêu cầu".

Nếu đang chạy không có người theo dõi trực tiếp (VD được giao chạy 1 Phase dài, không thể hỏi ngay) và bắt buộc phải chọn 1 hướng để không bị kẹt: **vẫn được code tiếp**, nhưng phải ghi rõ lựa chọn đó vào mục "Vấn đề tồn đọng / Sai khác so với plan" của phase doc, gắn nhãn `⚠️ GIẢ ĐỊNH — CẦN XÁC NHẬN`, kèm lý do tại sao chọn hướng đó. Không được âm thầm quyết định rồi không để lại dấu vết.

**Phân biệt rõ**: quyết định kỹ thuật nhỏ, không ảnh hưởng yêu cầu/UX/data đã có trong plan (đặt tên biến, cấu trúc file nội bộ, thứ tự viết code) → cứ làm, không cần hỏi. Chỉ dừng lại hỏi/ghi giả định khi ảnh hưởng đến: hành vi người dùng thấy được, cấu trúc dữ liệu, chi phí API, hoặc điều gì đó trái với những gì plan đã mô tả cụ thể.

### 2. Khi thực tế khác với plan đã viết — sửa lại chính plan, không chỉ sửa code

Nếu trong lúc code phát hiện: API/CLI của tool bên thứ 3 khác với plan mô tả, thư viện có behavior khác giả định, ngưỡng test (WER, sync tolerance...) cần chỉnh sau khi có số liệu thật, hoặc bất kỳ quyết định kiến trúc nào trong `docs/phase-N-*.md` không còn đúng → **cập nhật lại chính file `docs/phase-N-*.md` đó** (không chỉ âm thầm code khác đi). Doc phải luôn phản ánh đúng trạng thái/quyết định hiện tại — đây là nguồn để mở session mới ở máy khác code tiếp, nếu doc sai thì session sau sẽ lặp lại cùng sai lầm.

### 3. Ghi "Nhật ký triển khai thực tế" liên tục, không dồn đến cuối Phase

Mỗi file `docs/phase-N-*.md` có 2 mục ở cuối:
- **Nhật ký triển khai thực tế** — sau mỗi đơn vị công việc có ý nghĩa (xong 1 file/1 hàm quan trọng/1 quyết định đáng chú ý — không cần ghi việc vặt), thêm 1 dòng: ngày + việc đã làm/quyết định + lý do nếu khác plan gốc.
- **Vấn đề tồn đọng / Sai khác so với plan** — bug chưa fix, thiếu fixture/dependency người dùng cần tự chuẩn bị, giả định chưa được xác nhận, rủi ro phát hiện thêm ngoài dự kiến ban đầu.

Cập nhật ngay khi việc xảy ra, không đợi "xong hết Phase mới ghi 1 lần" — dễ quên chi tiết quan trọng.

### 4. Không báo "xong"/"pass" nếu chưa thực sự chạy lệnh verify

Luôn chạy thật lệnh test/verify ghi trong phase doc (`pytest`, `npm test`, `alembic upgrade head`, curl endpoint, v.v.), dán/đối chiếu kết quả thật. Không suy đoán hoặc giả định là sẽ pass. Nếu không thể chạy được (thiếu dependency/máy không hỗ trợ) → nói rõ là **chưa verify được**, không báo là "xong".

### 5. Checklist khi hoàn thành 1 Phase

- [ ] **Cả backend lẫn frontend tương ứng của Phase đã implement + test pass thật** — một Phase có phần UI người dùng thấy được (theo `PLAN.md`/phase doc) không được tính là Done nếu chỉ có backend. Quy ước frontend dùng chung: `docs/frontend-conventions.md`.
- [ ] Toàn bộ mục "Definition of Done" trong `docs/phase-N-*.md` đã tick, có bằng chứng thật (log lệnh chạy, không phải suy đoán).
- [ ] "Nhật ký triển khai thực tế" + "Vấn đề tồn đọng" đã cập nhật đầy đủ cho Phase đó.
- [ ] `CHANGELOG.md` thêm mục cho Phase.
- [ ] `docs/README.md` — tick trạng thái Phase từ ⬜ sang ✅.
- [ ] Hỏi người dùng xác nhận trước khi bắt đầu Phase tiếp theo (trừ khi đã được dặn "cứ code luôn không cần hỏi từng Phase").

**Không chuyển sang Phase tiếp theo nếu Phase hiện tại chưa tick đủ Definition of Done** — kể cả khi có sức ép thời gian; nếu bị chặn bởi 1 mục không tự giải quyết được (VD thiếu fixture audio thật), ghi rõ vào "Vấn đề tồn đọng" và hỏi người dùng cách xử lý thay vì tự bỏ qua.

### 6. Không mở rộng phạm vi ngoài Phase đang làm

Không thêm tính năng/refactor/tối ưu ngoài những gì phase doc yêu cầu, trừ khi người dùng yêu cầu trực tiếp trong conversation. Nếu trong lúc code phát hiện điều gì đáng làm ở Phase khác/tương lai → ghi vào "Vấn đề tồn đọng" của phase doc liên quan (mục con "Đề xuất cho Phase sau"), không tự làm luôn.

### 7. Quy ước code kỹ thuật

Xem [`docs/phase-0-setup.md`](./docs/phase-0-setup.md) mục "Quy ước đã thiết lập, PHẢI theo tiếp ở các Phase sau" (models mới, migration, enum, settings, API router, cài package Python qua proxy công ty...).

### 8. Ngôn ngữ

Báo cáo/comment quan trọng cho người dùng bằng tiếng Việt. Code, tên biến/hàm/class, docstring/comment trong code bằng tiếng Anh chuẩn convention.

## Trước khi bắt đầu code bất kỳ Phase nào — thứ tự đọc

1. File này (`CLAUDE.md`).
2. `PLAN.md` mục 0-3 (kiến trúc, tech stack, data model — nếu chưa nắm).
3. `docs/phase-N-*.md` của Phase đang làm — đọc hết, bao gồm cả "Nhật ký triển khai thực tế"/"Vấn đề tồn đọng" nếu đã có nội dung (Phase có thể đã làm dở ở session trước).
4. Chạy mục "Verify trước khi bắt đầu" ở đầu file phase đó — xác nhận Phase trước vẫn pass thật trên máy hiện tại trước khi code tiếp.
