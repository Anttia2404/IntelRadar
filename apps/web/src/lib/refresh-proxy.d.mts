export const REFRESH_TIMEOUT_MS: number;
export function isSameOriginRefresh(request: Request): boolean;
export function proxyRefresh(request: Request, fetchImpl?: typeof fetch): Promise<Response>;
