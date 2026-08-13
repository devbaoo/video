# Frontend — Quy ước dùng chung cho mọi Phase

File này gom các quy ước frontend áp dụng xuyên suốt dự án, để mỗi `docs/phase-N-*.md` không phải lặp lại boilerplate. Đọc file này **trước khi** đọc mục "Frontend" của phase doc đang làm.

## 1. UI design system — BẮT BUỘC theo, không tự chọn khác

- **Component library**: [shadcn/ui](https://ui.shadcn.com) (CLI hiện pin ở v3.8.5) trên nền [Radix primitives](https://www.radix-ui.com) (`radix-ui` package) + [Tailwind CSS v4](https://tailwindcss.com). Style variant: **`new-york`**. Base color: **`neutral`**.
- **Thêm component mới**: dùng CLI `npx shadcn@3.8.5 add <component>` (KHÔNG tự viết lại component đã có sẵn trong shadcn registry — Button, Input, Card, Table, Badge, Alert, Skeleton, Progress, Label, v.v. đều lấy qua CLI này để giữ đồng nhất style + accessibility của Radix).
- **Visual direction**: "Neutral/minimal SaaS dashboard" — nền trắng/xám nhạt, chữ đen/xám đậm, viền mảnh, bo góc vừa phải (`rounded-md`/`rounded-lg` mặc định của shadcn), **không** dùng gradient/shadow nặng/màu sắc rực rỡ tùy tiện.
- **Accent color — đúng 1 màu, KHÔNG thêm màu accent thứ 2**: indigo, áp qua CSS variable `--primary`/`--ring` trong `frontend/src/index.css`:
  - `:root` (light): `--primary: oklch(0.511 0.262 276.966)`, `--ring: oklch(0.585 0.233 277.117)`.
  - `.dark`: `--primary: oklch(0.585 0.233 277.117)` (sắc indigo nhạt hơn cho nền tối), `--ring: oklch(0.511 0.262 276.966)`.
  - Toàn bộ token khác (`background`, `card`, `border`, `muted`, `foreground`...) giữ nguyên grayscale mặc định của shadcn base "neutral" — không chỉnh.
- Không thêm CSS framework/component library thứ 2 (không Material UI, không Ant Design, không Bootstrap...) ở bất kỳ Phase nào, kể cả khi 1 component cụ thể "tiện hơn" ở thư viện khác — giữ 1 hệ thống thống nhất toàn app.

## 2. API client pattern

Mỗi resource backend có 1 file riêng trong `frontend/src/api/`:
- `client.ts` — nền chung: `apiFetch<T>(path, init?) => Promise<T>` (fetch wrapper, tự set `Content-Type: application/json`, parse JSON, throw `ApiError` khi `!response.ok`), `API_BASE_URL`/`WS_BASE_URL` đọc từ `import.meta.env.VITE_API_BASE_URL`/`VITE_WS_BASE_URL` (default `http://localhost:8000`/`ws://localhost:8000`).
- `{resource}.ts` (VD `projects.ts`, `episodes.ts`, `jobs.ts`, `subtitles.ts`, `translations.ts`, `subtitleBurn.ts`, `tts.ts`, `export.ts`) — export TypeScript type khớp chính xác Pydantic response model backend (tên field, enum `.value` string y hệt — không tự đặt tên khác) + các hàm gọi `apiFetch` (`listX`, `createX`, `getX`, ...).
- KHÔNG gọi `fetch` trực tiếp trong component/page — luôn qua 1 hàm ở `api/{resource}.ts`, để test mock được bằng `vi.spyOn(apiModule, 'fnName')`.

## 3. Data fetching & mutation — `@tanstack/react-query`

- Mọi GET dùng `useQuery({ queryKey: [...], queryFn: ... })`; mọi POST/PATCH/DELETE dùng `useMutation({ mutationFn: ..., onSuccess: () => queryClient.invalidateQueries({queryKey: [...]}) })`.
- Poll tiến độ gián tiếp qua list/detail query (không phải qua `JobProgress`) chỉ dùng `refetchInterval` dạng **hàm** khi thực sự cần (VD danh sách episode cần biết có job nào đang chạy để hiển thị đúng UI), trả `false` khi không còn gì active — tránh poll vô hạn không cần thiết.
- 1 `QueryClient` duy nhất tạo ở `main.tsx`, bọc `<App />` bằng `<QueryClientProvider>`.

## 4. `JobProgress` — component theo dõi tiến độ Job, TÁI SỬ DỤNG ở mọi Phase có Celery job

Định nghĩa tại `frontend/src/components/JobProgress.tsx`. Props:
```ts
interface JobProgressProps {
  jobId: number
  onTerminal?: (status: JobStatus) => void   // gọi khi status SUCCESS/FAILED, dùng để invalidate query liên quan
}
```
Hành vi: mở `new WebSocket(`${WS_BASE_URL}/ws/jobs/${jobId}`)` trong `useEffect`, parse JSON `{status, progress_percent, error_message}` mỗi message, hiển thị shadcn `Progress` + `Badge` (biến `destructive` khi `failed`) + `error_message` nếu có, đóng socket khi unmount.

**Mọi Phase từ Phase 1 trở đi có action tạo Celery Job (transcribe, translate, subtitle-burn, tts, export, blur-render...) đều dùng lại đúng component này** — KHÔNG viết lại logic WebSocket riêng. Nếu 1 Phase cần hiển thị thêm thông tin khác lúc đang chạy (VD % theo từng dòng), bọc `JobProgress` trong 1 component riêng của Phase đó thay vì sửa `JobProgress` dùng chung.

## 5. Điều hướng — state-based, không dùng router

`App.tsx` điều hướng giữa các trang bằng `useState` cục bộ (VD `selectedProjectId: number | null` quyết định hiển thị `ProjectsPage` hay `ProjectDetailPage`). Lý do: quy mô app hiện tại chỉ vài màn hình tuyến tính (Projects → Project detail → các bước xử lý trong 1 episode), chưa cần deep-link/back-button/URL-state.

**Khi nào nên đổi sang router** (VD `react-router`): nếu số lượng "màn hình" tăng vượt ~5-6 hoặc cần deep-link trực tiếp tới 1 episode/1 bước xử lý cụ thể (VD chia sẻ link, mở lại đúng tab đang dịch). Nếu 1 Phase sau cảm thấy cần, ghi đề xuất vào "Vấn đề tồn đọng" của phase doc đó, không tự ý đổi giữa chừng.

## 6. Testing pattern

- `frontend/src/test/renderWithProviders.tsx` — helper `render(ui)` có sẵn bọc `QueryClientProvider` (query/mutation `retry: false` để test nhanh, không chờ retry thật). Dùng cho mọi test page/component có gọi React Query.
- Mock `fetch`: `vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(...)))` cho test ở tầng `api/*.ts`; dùng `vi.spyOn(apiModule, 'fnName').mockResolvedValue(...)` + `vi.restoreAllMocks()` trong `afterEach` cho test ở tầng page/component (không mock `fetch` thô ở tầng này — mock đúng hàm API để test không phụ thuộc chi tiết network).
- Mock `WebSocket`: tạo 1 class giả (`FakeWebSocket`) có `url`, `onmessage`, `close = vi.fn()`, 1 helper `emit(data)` gọi `onmessage`, stub qua `vi.stubGlobal('WebSocket', FakeWebSocket)` + `vi.unstubAllGlobals()` trong `afterEach`.
- **Bắt buộc bọc `act()`** (từ `@testing-library/react`) quanh mọi lần gọi trực tiếp callback ra ngoài luồng `render()` (VD `fakeSocket.onmessage(...)`, `fakeSocket.emit(...)`) — nếu không, state update không được flush kịp trước khi assertion chạy, dẫn tới false negative khó debug.
- `useMutation({ mutationFn: someApiFn })` truyền thẳng hàm bare — TanStack Query v5 gọi hàm đó với **thêm 1 tham số context thứ 2** (`{client, meta, mutationKey}`). Khi assert `expect(spy).toHaveBeenCalledWith(...)` sẽ fail sai vì đối số thực tế có 2 phần tử — dùng `expect(spy.mock.calls[0][0]).toEqual(...)` thay vì `toHaveBeenCalledWith(...)` khi spy đó được dùng trực tiếp làm `mutationFn`.

## 7. TypeScript strict null checks với React Query

`query.data` luôn có kiểu `T | undefined` kể cả sau khi đã check `query.isLoading`/`query.isError` trong 1 chuỗi ternary khác — TypeScript không suy luận (narrow) qua các boolean flag không liên quan trực tiếp đến `data`. Dùng `(query.data ?? []).map(...)`/`.length` thay vì truy cập `query.data.map(...)` trực tiếp trong nhánh "đã qua loading/error".

## 8. Biến môi trường

`frontend/.env` (không commit, theo `.gitignore` chung của Vite):
```
VITE_API_BASE_URL=http://localhost:8000
VITE_WS_BASE_URL=ws://localhost:8000
```
Không set thì `api/client.ts` tự dùng default y hệt giá trị trên (đủ cho máy dev cá nhân chạy backend local).
