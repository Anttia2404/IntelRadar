"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { RefreshCw } from "lucide-react";

import { Button } from "@/components/ui/button";

type SourceResult = {
  source_id: string;
  source_name: string;
  http_status: number | null;
  state: "success" | "empty" | "failed";
  parsed: number;
  inserted: number;
  message: string;
};

type RefreshReport = { collected_at: string; sources: SourceResult[] };

export function RefreshButton() {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [report, setReport] = useState<RefreshReport | null>(null);

  async function refresh() {
    setBusy(true);
    setError("");
    setReport(null);
    try {
      const response = await fetch("/api/refresh", {
        method: "POST",
        headers: { Accept: "application/json" },
        body: undefined,
        cache: "no-store",
        credentials: "omit",
        redirect: "error",
        signal: AbortSignal.timeout(22_000),
      });
      const payload = await response.json() as RefreshReport | { error?: string };
      if (!response.ok || !("sources" in payload)) {
        throw new Error("error" in payload && typeof payload.error === "string"
          ? payload.error : "Không thể cập nhật nguồn tin.");
      }
      setReport(payload);
      router.refresh();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Không thể cập nhật nguồn tin.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="refresh-panel" aria-label="Cập nhật nguồn công khai">
      <div className="refresh-action">
        <div>
          <strong>Cập nhật thủ công</strong>
          <p>Gọi đúng ba nguồn công khai đã cấu hình; không tự chạy theo lịch.</p>
        </div>
        <Button type="button" onClick={refresh} disabled={busy} aria-busy={busy}>
          <RefreshCw aria-hidden="true" className={busy ? "refresh-spinner" : ""} />
          {busy ? "Đang cập nhật…" : "Cập nhật nguồn"}
        </Button>
      </div>
      {busy ? <p role="status" aria-live="polite">Đang lấy nguồn (tối đa khoảng 15 giây)…</p> : null}
      {error ? <p className="refresh-error" role="alert">{error}</p> : null}
      {report ? (
        <div className="refresh-report" role="status" aria-live="polite">
          <p>Kết quả theo nguồn — các mục đã lưu vẫn được giữ nếu nguồn lỗi.</p>
          <ul>
            {report.sources.map(source => (
              <li key={source.source_id}>
                <strong>{source.source_name}</strong>: {source.http_status === null ? "không có HTTP response" : `HTTP ${source.http_status}`}; {source.parsed} mục đọc, {source.inserted} mục mới; {source.state === "success" ? "thành công" : source.state === "empty" ? "không có mục" : source.message}
              </li>
            ))}
          </ul>
          <p>Feed đã được làm mới từ kho cục bộ.</p>
        </div>
      ) : null}
    </section>
  );
}
