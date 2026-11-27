# Cập nhật nguồn công khai thủ công

Lệnh này tạo đúng một request HTTPS cho mỗi nguồn được chọn. Mặc định lệnh thử cả ba nguồn trong allowlist; có thể dùng `--source` nhiều lần để giới hạn nguồn. URL không nhận từ người gọi. Không dùng cookie/token, không theo redirect và không có lịch chạy nền.

`--collected-at` là tùy chọn. Nếu bỏ qua, lệnh dùng thời điểm hiện tại cùng múi giờ cục bộ có offset UTC để ghi nhận lúc thu thập. Hãy truyền giá trị tường minh khi cần tái lập kết quả hoặc kiểm thử.

Chạy từ thư mục gốc của repository trên Windows PowerShell:

```powershell
python -B services/api/run_public_update.py --collected-at 2026-11-26T09:00:00+07:00
```

Chỉ cập nhật một nguồn:

```powershell
python -B services/api/run_public_update.py --collected-at 2026-11-26T09:00:00+07:00 --source python-blog
```

ID cố định là `python-blog`, `github-blog-changelog` và `fastapi-releases`. Host yêu cầu kết nối là `blog.python.org`, `github.blog` và `api.github.com`. Cần quyền mạng HTTPS tới host tương ứng; lần chạy thực tế không được thực hiện trong phiên này. Timeout, HTTP 429/403, redirect, giới hạn kích thước hoặc payload sai được báo riêng theo nguồn. Lỗi nguồn này không dừng thử các nguồn còn lại.

Kết quả JSON nêu trạng thái, số mục nhận được và số mục mới lưu mỗi nguồn. Nguồn rỗng không ghi database. Mỗi nguồn hợp lệ được lưu trong giao dịch riêng; các lỗi fetch/parser/lưu giữ nguyên dữ liệu cũ. Lặp lại lệnh khử trùng theo URL canonical.

Exit code: `0` nếu không nguồn nào lỗi (nguồn rỗng vẫn là thành công), `1` nếu một phần thành công và một phần lỗi, `2` nếu mọi nguồn lỗi hoặc đối số sai. Lệnh chỉ lưu trường nguồn đã chuẩn hóa; summary vẫn là văn bản nguyên gốc của nguồn, không có phần phân tích AI. Nút **Đã lưu** trong giao diện local đọc cùng SQLite runtime.

Nếu mạng bị chặn, dùng luồng offline hiện có để nạp RSS/Atom/JSON releases do bạn đặt trong workspace:

```powershell
python -B services/api/run_intel_radar.py --input services/api/tests/fixtures/sample.rss --format rss --source-id sample-rss --source-name "Sample RSS" --collected-at 2026-11-26T09:00:00+07:00 --mode feed
```

Fixture trong lệnh trên là dữ liệu tổng hợp để kiểm tra parser, không phải bản tin sản phẩm và không ghi store.
