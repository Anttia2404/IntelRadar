# Nghiệm thu cục bộ Intel Radar

Chạy từ thư mục gốc repository trên Windows PowerShell. Các lệnh dưới đây không cài gói và không gọi nguồn Internet.

```powershell
python -B -m unittest discover -s services/api/tests -t services/api
node services/api/tests/watchlist_ui.test.js
python -B services/api/run_scheduler.py
python -B services/api/run_scheduler.py --simulate
python -B services/api/run_local_ui.py
```

## Đã có trong lát cắt local

- Bộ đọc RSS/Atom và GitHub releases, feed hợp nhất, loại trùng, watchlist và Daily Briefing theo timezone.
- CLI cập nhật nguồn công khai thủ công, dùng allowlist HTTPS cố định; mặc định một request cho mỗi nguồn chọn, lưu nguyên tử theo nguồn và tiếp tục khi nguồn khác lỗi.
- Kho SQLite cục bộ opt-in, nút lưu tường minh trong UI, đọc lại Saved Feed sau khi khởi động lại.
- Watchlist giao diện được lưu trong localStorage có phiên bản theo origin, tối đa 20 từ khóa, mỗi từ tối đa 80 ký tự Unicode. Kết quả dùng các tin đã lưu; khớp chuỗi con NFKC không phân biệt hoa thường trên tiêu đề và tóm tắt nguồn.
- Giá trị watchlist trong localStorage được chặn đồng nhất khi đọc/ghi ở 32.768 đơn vị UTF-16; từ khóa từ chối ký tự điều khiển. Round-trip 20 từ khóa × 80 code point Unicode, gồm biểu diễn JSON escape dài, đã được test.
- Lịch foreground có dry-run mặc định, giờ mặc định 08:00 `Asia/Ho_Chi_Minh` và chế độ mô phỏng không mạng/không ghi store. Với một tiến trình foreground, các lượt chạy tuần tự; slot trễ quá 30 giây bị bỏ qua, không chạy bù hay retry.

Daily Briefing vẫn đọc các bản ghi đã lưu qua feed hiện có; không gửi bản tin ra ngoài. Nếu đóng tiến trình, lịch không chạy. `Ctrl+C` dừng tiến trình foreground. Không cài Task Scheduler, Windows Service hay automation.

## Chưa đạt trong MVP

- Lịch chạy thật cần được người vận hành chủ động bật trong terminal bằng `python -B services/api/run_scheduler.py --foreground --live`; lệnh này sẽ chờ đến slot kế tiếp và gọi ba host trong allowlist. Chưa thực hiện live test trong phiên này.
- Không có catch-up khi ứng dụng tắt, retry, lịch chạy nền hoặc đảm bảo chạy nếu máy ngủ/tắt. Hai tiến trình scheduler được khởi chạy riêng cũng không có khóa liên tiến trình.
- UI hiện là preview HTML/Python stdlib, chưa phải stack mục tiêu Next.js/FastAPI. Kho SQLite là bước local tạm thời, chưa thay PostgreSQL. Lịch hiện dùng vòng lặp stdlib foreground; APScheduler vẫn là đích kiến trúc khi cài đặt dependency được duyệt.
- Chưa có xác thực đa người dùng, triển khai production, migrations PostgreSQL hay Daily Briefing gửi đi.

## Quyền cần có cho bước sau

- Live test: người dùng phải chủ động chạy cờ `--live`; môi trường cần HTTPS outbound tới `blog.python.org`, `github.blog` và `api.github.com`, cùng quyền ghi vào thư mục runtime đáng tin cậy. Không cần token hay cookie cho các nguồn đã chọn.
- Chuyển sang stack mục tiêu: quyền cài dependency đã duyệt (Next.js, FastAPI, PostgreSQL driver và APScheduler), cấu hình/kết nối PostgreSQL cùng quyền tạo schema/migration, môi trường phát triển Node/Python, và quyền triển khai dịch vụ/hosting đã được cấp. Thông tin xác thực phải được cấp qua cơ chế quản lý secret của môi trường triển khai; không đưa vào repository.

Chế độ `--simulate` chỉ báo slot kế tiếp cùng trạng thái mô phỏng; nó không tải fixture, gọi nguồn, mở store hay ghi dữ liệu.
