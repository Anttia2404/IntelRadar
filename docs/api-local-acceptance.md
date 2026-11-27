# FastAPI API — nghiệm thu local

## Chạy offline

Từ thư mục gốc repository:

```powershell
python -B -m unittest discover -s services/api/tests -t services/api
```

Test dùng `unittest` và `fastapi.testclient.TestClient` in-process; không cần pytest, server ngoài, DB hay network. Các bản ghi test được inject vào provider trong bộ nhớ.

## Chạy API cục bộ

Môi trường đã kiểm tra có Python 3.13.7, FastAPI 0.115.5, Starlette 0.41.3, Pydantic 2.10.3, HTTPX 0.28.0 và Uvicorn 0.32.1. Đây là phiên bản cài trên host, không phải lựa chọn dependency đã cam kết cho dự án. Hiện chưa có `pyproject.toml`, `requirements.txt` hoặc lockfile trong repository; không tạo lockfile giả.

```powershell
python -B -m uvicorn intel_radar.api:create_app --factory --app-dir services/api --host 127.0.0.1 --port 8000
```

Các route GET:

- `/health` không mở database.
- `/api/v1/feed` trả feed đã khử trùng từ store SQLite nếu đã có; database thiếu thì feed rỗng.
- `/api/v1/watchlist?keyword=AI&keyword=security` dùng logic NFKC/casefold hiện có, khớp chuỗi con theo bất kỳ keyword nào trong title hoặc source summary.
- `/api/v1/briefing?day=2026-11-26&timezone=%2B07%3A00` tạo briefing từ bản ghi đã lưu; có thể bỏ `day` để dùng ngày hiện tại ở Asia/Ho_Chi_Minh.

API chỉ có GET. SQLite được mở read-only theo yêu cầu từng route dữ liệu; import module, tạo app và health check không đọc store. Không có fixture production.

## Bằng chứng và giới hạn

- Projection feed/watchlist/briefing được kiểm thử riêng, không phụ thuộc FastAPI.
- FastAPI TestClient kiểm tra health, các route đọc, validation, store vắng mặt/lỗi và việc không có route ghi.
- Migration `services/api/migrations/0001_initial.sql` được kiểm tra các ràng buộc bằng test văn bản. Migration chưa chạy; host không có `psycopg`/`psycopg2`, PostgreSQL server chưa được kiểm tra.
- Schema tạo bảng `sources` và `news_items`, FK source, URL canonical unique và các trường thời gian `TIMESTAMPTZ`. Không thêm extension pgvector vì chưa có embedding/semantic-search use case.
- API chưa được chạy bằng Uvicorn trong lượt nghiệm thu; bước đó sẽ chạm vào host loopback. SQLite runtime không được đọc hoặc thay đổi trong test.
- Chưa có frontend Next.js, APScheduler, PostgreSQL repository implementation, auth, migrations runner hay deploy.

Để kiểm tra live local, cần quyền chạy Uvicorn và đọc thư mục runtime dự án. Để áp dụng migration sau này cần một PostgreSQL đã được phê duyệt, thông tin kết nối qua secret manager/environment và quyền tạo schema. Việc chọn/khai báo dependency dự án cần quyết định phiên bản và manifest riêng; không suy ra từ package đã cài trên host.
