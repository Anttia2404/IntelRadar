import { ArrowUpRight, CalendarDays, ListFilter, Radio, Sparkles } from "lucide-react";
import {
  fetchBriefing,
  fetchFeed,
  fetchWatchlist,
  type BriefingResponse,
  type FeedResponse,
  type NewsRecord,
  type WatchlistResponse,
} from "@/lib/api";
import { safeExternalHref, validateWatchlistTerms } from "@/lib/api-contract.mjs";
import { ViewTabs } from "@/components/view-tabs";
import { RefreshButton } from "@/components/refresh-button";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

export const dynamic = "force-dynamic";
export const revalidate = 0;

type SearchParams = Record<string, string | string[] | undefined>;
type PageProps = { searchParams: Promise<SearchParams> };
type ViewData = FeedResponse | WatchlistResponse | BriefingResponse;
type View = "feed" | "watchlist" | "briefing";

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

function localToday(): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Ho_Chi_Minh",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date());
  const part = (type: string) => parts.find(value => value.type === type)?.value ?? "";
  return `${part("year")}-${part("month")}-${part("day")}`;
}

function validateDay(value: string): string {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) throw new Error("Ngày cần có dạng YYYY-MM-DD.");
  const parsed = new Date(`${value}T00:00:00.000Z`);
  if (!Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== value) {
    throw new Error("Ngày không hợp lệ.");
  }
  return value;
}

function formatVietnamTime(value: string): string {
  const parsed = new Date(value);
  if (!Number.isFinite(parsed.getTime())) return "Thời gian không hợp lệ";
  return new Intl.DateTimeFormat("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    dateStyle: "medium",
    timeStyle: "short",
  }).format(parsed);
}

function NewsCard({ item }: { item: NewsRecord }) {
  const href = safeExternalHref(item.original_url);
  const timestamp = item.published_at ?? item.collected_at;
  const timeLabel = item.published_at ? "Đăng" : "Thu thập";
  return (
    <Card asChild className="news-card">
      <article>
        <CardHeader className="card-meta">
          <span className="source-name">{item.source_name}</span>
          <span className="source-id">{item.source_id}</span>
          <time dateTime={timestamp}>{timeLabel}: {formatVietnamTime(timestamp)}</time>
        </CardHeader>
        <CardTitle>{item.title}</CardTitle>
        <CardContent className="news-content">
          {item.source_summary ? (
            <p className="summary"><span>Tóm tắt từ nguồn</span>{item.source_summary}</p>
          ) : null}
          {href ? (
            <Button asChild variant="link" size="sm">
              <a href={href} target="_blank" rel="noopener noreferrer">
                Mở nguồn <ArrowUpRight aria-hidden="true" />
              </a>
            </Button>
          ) : <span className="unsafe-link">Liên kết nguồn không hợp lệ</span>}
        </CardContent>
      </article>
    </Card>
  );
}

function EmptyState({ children }: { children: string }) {
  return (
    <Card asChild className="empty-state">
      <section><Sparkles aria-hidden="true" /><p>{children}</p></section>
    </Card>
  );
}

function ErrorState() {
  return (
    <Card asChild className="error-state">
      <section role="alert">
        <h2>Không đọc được dữ liệu</h2>
        <p>FastAPI cục bộ không phản hồi. Hãy chạy API theo hướng dẫn local rồi tải lại trang.</p>
      </section>
    </Card>
  );
}

export default async function HomePage({ searchParams }: PageProps) {
  const params = await searchParams;
  const requestedView = first(params.view);
  const view: View = requestedView === "watchlist" || requestedView === "briefing" ? requestedView : "feed";
  const requestedDay = first(params.day);
  const rawKeywords = first(params.keywords) ?? "";
  let data: ViewData | null = null;
  let failed = false;
  let keywords: string[] = [];
  let day = localToday();

  try {
    if (view === "feed") {
      data = await fetchFeed();
    } else if (view === "watchlist") {
      keywords = validateWatchlistTerms(rawKeywords.split(","));
      if (keywords.length > 0) data = await fetchWatchlist(keywords);
    } else {
      day = requestedDay ? validateDay(requestedDay) : localToday();
      data = await fetchBriefing(day);
    }
  } catch {
    failed = true;
  }

  const records: NewsRecord[] = data === null ? [] :
    data.mode === "briefing" ? data.entries : data.items;
  const duplicatesRemoved = data && data.mode !== "briefing" ? data.duplicates_removed : 0;
  const pageTitle = view === "feed" ? "Intelligence Feed" : view === "watchlist" ? "Watchlist" : "Daily Briefing";

  return (
    <>
    <a className="skip-link" href="#main-content">Bỏ qua điều hướng</a>
    <main className="shell" id="main-content" tabIndex={-1}>
      <header className="masthead">
        <div>
          <p className="eyebrow">INTEL RADAR <span>·</span> LOCAL API</p>
          <h1>{pageTitle}</h1>
          <p className="lead">Theo dõi tin nguồn, lọc watchlist và đọc Daily Briefing theo giờ Việt Nam.</p>
        </div>
        <span className="connection-badge"><span className="badge-dot" /><Radio aria-hidden="true" /> FastAPI cục bộ</span>
      </header>

      <ViewTabs value={view} />

      {view === "feed" ? <RefreshButton /> : null}

      {view === "watchlist" ? (
        <Card asChild className="filter-panel">
        <form action="/" method="get">
          <input type="hidden" name="view" value="watchlist" />
          <label htmlFor="keywords">Từ khóa theo dõi</label>
          <div className="form-row">
            <Input id="keywords" name="keywords" type="search" maxLength={1700}
              defaultValue={rawKeywords} placeholder="AI, bảo mật, Python" />
            <Button type="submit"><ListFilter aria-hidden="true" />Lọc tin đã lưu</Button>
          </div>
          <p>Phân cách nhiều từ khóa bằng dấu phẩy. Khớp chuỗi con NFKC, không phân biệt hoa thường; tìm trong tiêu đề và tóm tắt nguồn.</p>
        </form>
        </Card>
      ) : null}

      {view === "briefing" ? (
        <Card asChild className="filter-panel date-filter">
        <form action="/" method="get">
          <input type="hidden" name="view" value="briefing" />
          <label htmlFor="day">Ngày bản tin · Asia/Ho_Chi_Minh (UTC+07:00)</label>
          <div className="form-row">
            <Input id="day" name="day" type="date" defaultValue={day} />
            <Button type="submit"><CalendarDays aria-hidden="true" />Xem bản tin</Button>
          </div>
        </form>
        </Card>
      ) : null}

      {failed ? <ErrorState /> : (
        <>
          <div className="results-heading" aria-live="polite">
            <div>
              <p className="eyebrow">{view === "feed" ? "TIN ĐÃ LƯU" : view === "watchlist" ? "KẾT QUẢ WATCHLIST" : "BẢN TIN NGÀY"}</p>
              <h2>{view === "feed" ? "Mới nhất" : view === "watchlist" ? "Tin khớp từ khóa" : data?.mode === "briefing" ? data.day : day}</h2>
            </div>
            {data && data.mode !== "briefing" ? (
              <span className="result-count">{records.length} mục · bỏ trùng {duplicatesRemoved}</span>
            ) : null}
            {data?.mode === "briefing" ? <span className="result-count">Múi giờ {data.timezone}</span> : null}
          </div>

          {data?.mode === "watchlist" ? <p className="match-note">{data.match_rule}</p> : null}
          {view === "watchlist" && keywords.length === 0 ? (
            <EmptyState>Nhập một hoặc nhiều từ khóa để lọc các bản tin trong kho Đã lưu.</EmptyState>
          ) : records.length === 0 ? (
            <EmptyState>Chưa có tin phù hợp trong kho dữ liệu đã lưu.</EmptyState>
          ) : (
            <section className="news-list" aria-label="Danh sách tin">
              {records.map((item, index) => <NewsCard key={`${item.source_id}:${item.original_url}:${index}`} item={item} />)}
            </section>
          )}
        </>
      )}

      <footer className="page-footer">
        Dữ liệu lấy từ FastAPI local. Tiêu đề và tóm tắt hiển thị nguyên văn từ nguồn; không tạo phân tích AI.
      </footer>
    </main>
    </>
  );
}
