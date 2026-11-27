# Nghiệm thu cục bộ Intel Radar

Các lệnh dưới đây chạy từ PowerShell, không cần gọi nguồn tin trực tiếp. Dùng `python -B` để tránh ghi bytecode. Không dùng database runtime khi kiểm tra giao diện.

## Next.js production: demo trong bộ nhớ

Từ thư mục gốc repository, mở hai cửa sổ PowerShell. Build nếu `.next` chưa có hoặc dependency đã đổi:

```powershell
Set-Location apps/web
$env:NEXT_TELEMETRY_DISABLED = "1"
npm run typecheck
npm run build
npm start -- --hostname 127.0.0.1 --port 3000
```

Ở cửa sổ thứ hai, từ thư mục gốc, chạy API chỉ chứa ba bản ghi tổng hợp. Launcher giữ chúng trong bộ nhớ, không mở SQLite/PostgreSQL và không gọi mạng:

```powershell
python -B services/api/run_ui_demo_api.py
```

Mở `http://127.0.0.1:3000`. Các thẻ đều có nhãn `DEMO` và `KHÔNG PHẢI TIN THẬT`; ví dụ FastAPI cho phép thử Watchlist, bản ghi thứ ba dùng để thử bộ lọc rỗng. Dừng từng cửa sổ bằng `Ctrl+C`.

## Chạy hằng ngày bằng một lệnh

Từ thư mục gốc, chạy:

One-time build (and after source updates): run `npm.cmd run build` in `apps/web`.

```powershell
python -B services/api/run_local_app.py
```

Mở `http://127.0.0.1:3000/`. Lệnh foreground khởi chạy FastAPI `127.0.0.1:8000` và Next.js `127.0.0.1:3000`; nhấn `Ctrl+C` để dừng. Nếu một cổng bận, launcher báo lỗi và không dừng tiến trình khác.

Khởi động không gọi nguồn. Trên Feed, nhấn **Cập nhật nguồn** để gọi thủ công đúng ba URL allowlist; mỗi nguồn tối đa một GET, timeout 5 giây, chạy tuần tự. UI báo HTTP, số mục parse và số mục mới theo nguồn rồi đọc lại Feed. Lỗi một nguồn không xóa dữ liệu đã lưu.

Tin được lưu ở `.local-intel-radar/intel-radar-daily.sqlite3`, một kho mới riêng và được Git ignore; không mở hoặc migrate `services/api/runtime/intel-radar.sqlite3` hiện có. Có thể chọn đường dẫn tương đối khác nằm dưới `.local-intel-radar` bằng `INTEL_RADAR_DAILY_DB_PATH` trước khi khởi chạy; không truyền đường dẫn qua HTTP. SQLite dùng cho luồng daily này. PostgreSQL vẫn là lựa chọn opt-in riêng và đã được kiểm thử; nút refresh hiện không ghi PostgreSQL. Schema PostgreSQL là SQL migration áp thủ công, không dùng Alembic.

## Preview Python offline

```powershell
Set-Location .
python -B services/api/run_local_ui.py
```

Mở `http://127.0.0.1:8765`, chọn **Dùng dữ liệu mẫu** và xác nhận trạng thái nói rõ dữ liệu mẫu, nút lưu tin bị vô hiệu hóa. Watchlist giao diện được lưu trong localStorage của trình duyệt, không phải SQLite. Demo không mở store. Dừng bằng `Ctrl+C`.

Để xem dữ liệu đã lưu qua API thay vì demo, từ thư mục gốc chạy:

```powershell
python -B -m uvicorn intel_radar.api:create_app --factory --app-dir services/api --host 127.0.0.1 --port 8000
```

`create_app()` mặc định chọn SQLite read-only. Nó chỉ mở kho runtime hiện hữu khi có yêu cầu đọc dữ liệu và không tạo kho nếu thiếu. PostgreSQL phải được chọn rõ bằng `backend="postgres"` cùng `postgres_connection_factory` do người vận hành inject. Nếu PostgreSQL được chọn mà lỗi, API trả 503 và không fallback sang SQLite. Khởi tạo app/health không mở kết nối; API không tự áp migration.

## Danh sách nghiệm thu UI

- Feed: thấy tiêu đề, nguồn, thời gian Việt Nam và liên kết nguồn; nhãn demo nhìn thấy rõ.
- Watchlist: thử `FastAPI`, rồi một từ khóa không khớp; có kết quả và trạng thái rỗng tương ứng.
- Bản tin: chọn ngày có fixture, xác nhận múi giờ `Asia/Ho_Chi_Minh` (+07:00).
- Bàn phím: Tab để thấy focus và liên kết bỏ qua điều hướng; dùng phím mũi tên để chuyển tab.
- Responsive: thử chiều rộng 390 px; nội dung không tràn ngang, thanh tab có thể cuộn ngang.
- Preview Python: thêm từ khóa, tải lại trang để xác nhận lưu cục bộ, xóa từ khóa; thử trạng thái Feed trống trước khi chọn demo.

Các bước trên đã được kiểm tra trên bản Next production và preview Python trong tab trình duyệt kiểm thử riêng. Chúng không chứng nhận triển khai production, hỗ trợ đa người dùng hay kiểm tra trên thiết bị vật lý.

## Kiểm thử offline

Từ thư mục gốc:

```powershell
python -B -m unittest discover -s services/api/tests -t services/api
node services/api/tests/watchlist_ui.test.js
node apps/web/tests/api-contract.test.mjs
node apps/web/tests/local-refresh.test.mjs
```

Để kiểm tra source Next riêng, tại `apps/web` chạy `npm run typecheck` và `npm run build` sau khi dependency đã được cài từ lockfile.

## Giới hạn

- Preview Python dùng vòng lặp HTML/Python stdlib; Next.js/FastAPI là đường giao diện mục tiêu. Bản demo API ở trên dành cho xem UI và chỉ có dữ liệu tổng hợp.
- SQLite là kho local tạm thời; PostgreSQL là đích kiến trúc. Không dùng dữ liệu demo để kiểm tra migration hay độ tin cậy dữ liệu thật.
- Scheduler chỉ chạy foreground khi người dùng chủ động bật. Mặc định là dry-run; ứng dụng tắt thì lịch không chạy. Không có Task Scheduler hoặc service nền.
- APScheduler adapter đã có; dependency pin/hash nằm trong `services/api/requirements-scheduler.txt`. Mặc định `run_scheduler.py` chỉ in giờ chạy kế tiếp; `--simulate` không gọi mạng hay ghi store. Lịch thật chạy foreground khi truyền đồng thời `--foreground --live`, sau khi cài requirements đó; dừng bằng Ctrl+C. Không cài Task Scheduler hoặc service nền.
- PostgreSQL repository, API read path qua connection injection và SQL migration đầu tiên đã được kiểm tra với PostgreSQL test cluster cô lập. Migration `services/api/migrations/0001_initial.sql` được áp thủ công. Dự án hiện không có Alembic dependency hoặc Alembic runner. pgvector chưa dùng. SQLite vẫn là backend mặc định read-only; PostgreSQL không tự chọn và không fallback.
- Live refresh cần người vận hành chủ động chạy lệnh `--live` và quyền HTTPS outbound tới ba host allowlist `blog.python.org`, `github.blog`, `api.github.com`; không cần token/cookie. Không chạy refresh tự động.
- Stack mục tiêu cần môi trường Node/Python, dependency đã khóa, PostgreSQL test riêng và quyền tạo schema/migration. Bí mật phải được cấp qua kho secret của môi trường, không ghi vào repository.
