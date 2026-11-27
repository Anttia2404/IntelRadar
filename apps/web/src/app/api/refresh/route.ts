import { proxyRefresh } from "@/lib/refresh-proxy.mjs";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

export async function POST(request: Request): Promise<Response> {
  return proxyRefresh(request);
}
