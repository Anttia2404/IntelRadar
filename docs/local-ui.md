# Intel Radar local UI (preview)

Watchlist tạm trong ô lọc không tự được lưu. Bấm **Lưu từ khóa** để thêm tối đa 20 mục, mỗi mục tối đa 80 ký tự; danh sách nằm trong `localStorage` có phiên bản của origin/trình duyệt này, không tạo tệp hay gửi đến dịch vụ bên thứ ba. Dữ liệu cũ hỏng hoặc trình duyệt chặn bộ nhớ không làm feed ngừng hoạt động; khi bộ nhớ bị chặn, các thay đổi chỉ còn trong phiên đang mở. Có thể xóa từng mục. **Tìm trong watchlist đã lưu** lọc riêng các tin trong kho Đã lưu theo bất kỳ từ khóa nào, dạng chuỗi con NFKC không phân biệt hoa thường, trên tiêu đề và tóm tắt do nguồn cung cấp.

Bản giao diện tạm thời chạy offline để thử Intelligence Feed. Nó không thay stack Next.js/FastAPI đã chọn trong kiến trúc.

Chạy từ thư mục gốc trên Windows:

```powershell
python -B services/api/run_local_ui.py
```

Mở `http://127.0.0.1:8765`; nhấn Ctrl+C trong terminal để dừng. Server chỉ bind `127.0.0.1`.

Chọn tệp RSS 2.0, Atom 1.0 hoặc GitHub releases JSON trong trình duyệt. Trình duyệt đọc tệp do bạn chọn và chỉ gửi nội dung đến dịch vụ local; request không nhận đường dẫn tệp. Kích thước tối đa 1 MiB. GitHub JSON được ghi nguồn là bản nhập cục bộ và chỉ dùng URL GitHub hợp lệ có ngay trong payload, không tự gán sang FastAPI.

Nút demo dùng fixture tổng hợp có nhãn rõ, không phải tin hiện tại. Preview và demo không ghi dữ liệu. Sau khi xem preview, bấm **Lưu vào Intel Radar** nếu muốn ghi các bản ghi đã chuẩn hóa vào SQLite cục bộ. Nút **Đã lưu** đọc lại từ store sau khi server khởi động lại; xem danh sách không tự tạo database. Lưu lặp lại được khử trùng theo khóa URL canonical.

Database runtime nằm tại `services/api/runtime/intel-radar.sqlite3` và được `.gitignore` bỏ qua. Store từ chối reparse point, hard link, file lạ và database không nhận dạng. Hãy đặt repository trong thư mục mà bạn tin cậy và kiểm soát. Các kiểm tra này không bảo vệ khỏi tiến trình local độc hại có thể hoán đổi file đồng thời.

Ứng dụng chưa kết nối mạng, refresh theo lịch, xác thực hay dịch vụ ngoài. Daily Briefing dùng UTC+07:00. Tiêu đề và tóm tắt được render như văn bản; chỉ liên kết HTTP(S) hợp lệ mới có thể mở.
