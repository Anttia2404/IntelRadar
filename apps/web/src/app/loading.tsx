export default function Loading() {
  return (
    <main className="shell" aria-busy="true" aria-live="polite">
      <div className="loading-card">
        <span className="eyebrow">INTEL RADAR</span>
        <h1>Đang tải dữ liệu từ API cục bộ…</h1>
        <p>Nếu FastAPI chưa chạy, trang sẽ báo trạng thái lỗi.</p>
      </div>
    </main>
  );
}
