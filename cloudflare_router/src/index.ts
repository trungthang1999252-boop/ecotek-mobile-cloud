const DEFAULT_RENDER_URL = "https://ecotek-cloud-phone.onrender.com";
const HEALTH_CACHE_POSITIVE_TTL_SECONDS = 15;
const HEALTH_CACHE_NEGATIVE_TTL_SECONDS = 8;
const HEALTH_TIMEOUT_MS = 3500;
const HEALTH_RETRY_TIMEOUT_MS = 2500;
const MAX_FALLBACK_CLONE_BYTES = 10 * 1024 * 1024;
const KV_KEY_PC_URL = "pc_url";
const KV_KEY_PC_META = "pc_meta";
const TUNNEL_DEAD_STATUSES = new Set([502, 503, 530]);
const RENDER_WAKING_STATUSES = new Set([502, 503, 504]);

const RENDER_WAKING_HTML = `<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta http-equiv="refresh" content="4">
  <title>Đang đánh thức máy chủ dự phòng Render...</title>
  <style>
    * { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 20px;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: #0f172a;
      color: #f8fafc;
    }
    .card {
      width: 100%;
      max-width: 440px;
      padding: 28px 24px;
      border-radius: 16px;
      background: #1e293b;
      border: 1px solid #334155;
      box-shadow: 0 12px 32px rgba(0, 0, 0, 0.35);
      text-align: center;
    }
    h1 {
      margin: 0 0 12px;
      font-size: 1.25rem;
      line-height: 1.4;
      color: #fbbf24;
    }
    p {
      margin: 0 0 22px;
      font-size: 0.975rem;
      line-height: 1.6;
      color: #cbd5e1;
    }
    button {
      appearance: none;
      border: none;
      border-radius: 10px;
      padding: 12px 20px;
      font-size: 0.95rem;
      font-weight: 600;
      background: #3b82f6;
      color: #ffffff;
      cursor: pointer;
    }
    button:hover {
      background: #2563eb;
    }
  </style>
</head>
<body>
  <main class="card">
    <h1>⏳ Đang đánh thức máy chủ dự phòng Render...</h1>
    <p>Máy tính đang ngoại tuyến. Hệ thống đang tự động khởi động Render và sẽ tự tải lại sau 4 giây.</p>
    <button type="button" onclick="window.location.reload()">Tải lại ngay</button>
  </main>
</body>
</html>`;

interface PcMeta {
  pc_url: string;
  updated_at: string;
}

function jsonResponse(body: unknown, status = 200, extraHeaders?: HeadersInit): Response {
  const headers = new Headers(extraHeaders);
  headers.set("Content-Type", "application/json; charset=utf-8");
  return new Response(JSON.stringify(body), { status, headers });
}

export async function verifySecret(provided: string, expected: string): Promise<boolean> {
  const encoder = new TextEncoder();
  const [providedHash, expectedHash] = await Promise.all([
    crypto.subtle.digest("SHA-256", encoder.encode(provided)),
    crypto.subtle.digest("SHA-256", encoder.encode(expected)),
  ]);
  return crypto.subtle.timingSafeEqual(providedHash, expectedHash);
}

function getRenderUrl(env: Env): string {
  return (env.RENDER_URL || DEFAULT_RENDER_URL).replace(/\/+$/, "");
}

function getHealthCacheUrl(pcUrl: string): string {
  return `https://health.ecotek-router.internal/?u=${encodeURIComponent(pcUrl)}`;
}

async function getCachedHealth(pcUrl: string): Promise<boolean | null> {
  try {
    const cached = await caches.default.match(getHealthCacheUrl(pcUrl));
    if (!cached) {
      return null;
    }
    const text = (await cached.text()).trim();
    if (text === "1") return true;
    if (text === "0") return false;
    return null;
  } catch {
    return null;
  }
}

async function setCachedHealth(pcUrl: string, alive: boolean): Promise<void> {
  try {
    const ttl = alive ? HEALTH_CACHE_POSITIVE_TTL_SECONDS : HEALTH_CACHE_NEGATIVE_TTL_SECONDS;
    const cacheResp = new Response(alive ? "1" : "0", {
      headers: {
        "Cache-Control": `max-age=${ttl}`,
        "Content-Type": "text/plain; charset=utf-8",
      },
    });
    await caches.default.put(getHealthCacheUrl(pcUrl), cacheResp);
  } catch {
    // Gracefully ignore Cache API unavailability in tests or restricted environments.
  }
}

async function deleteHealthCache(pcUrl: string): Promise<void> {
  try {
    await caches.default.delete(getHealthCacheUrl(pcUrl));
  } catch {
    // Gracefully ignore Cache API unavailability in tests or restricted environments.
  }
}

function isDisallowedIpv4(ip: string): boolean {
  const parts = ip.split(".");
  if (parts.length !== 4) return false;
  const octets = parts.map((p) => {
    if (!/^\d+$/.test(p)) return -1;
    const n = Number(p);
    return n >= 0 && n <= 255 ? n : -1;
  });
  if (octets.some((n) => n < 0)) return false;

  const [a, b] = octets;
  if (a === 0) return true; // 0.0.0.0/8
  if (a === 10) return true; // 10.0.0.0/8
  if (a === 100 && b >= 64 && b <= 127) return true; // 100.64.0.0/10 (CGNAT)
  if (a === 127) return true; // 127.0.0.0/8 (loopback)
  if (a === 169 && b === 254) return true; // 169.254.0.0/16 (link-local)
  if (a === 172 && b >= 16 && b <= 31) return true; // 172.16.0.0/12
  if (a === 192 && b === 168) return true; // 192.168.0.0/16
  if (a === 198 && (b === 18 || b === 19)) return true; // 198.18.0.0/15 (benchmarking)
  if (a >= 224) return true; // Multicast & reserved
  return false;
}

function isDisallowedIpv6(hostname: string): boolean {
  const bare = hostname.startsWith("[") && hostname.endsWith("]") ? hostname.slice(1, -1) : hostname;
  if (!bare.includes(":")) return false;
  const lower = bare.toLowerCase();

  if (lower === "::" || lower === "::1" || lower === "0:0:0:0:0:0:0:1" || lower === "0:0:0:0:0:0:0:0") {
    return true;
  }
  if (lower.startsWith("fe80:") || lower.startsWith("fe9") || lower.startsWith("fea") || lower.startsWith("feb")) {
    return true; // Link-local fe80::/10
  }
  if (lower.startsWith("fc") || lower.startsWith("fd")) {
    return true; // Unique local fc00::/7
  }
  if (lower.startsWith("::ffff:")) {
    const mapped = lower.slice("::ffff:".length);
    if (isDisallowedIpv4(mapped)) {
      return true;
    }
    const hexGroups = mapped.split(":");
    if (hexGroups.length === 2 && /^[0-9a-f]{1,4}$/.test(hexGroups[0]) && /^[0-9a-f]{1,4}$/.test(hexGroups[1])) {
      const hi = parseInt(hexGroups[0], 16);
      const lo = parseInt(hexGroups[1], 16);
      const ipv4 = `${(hi >> 8) & 0xff}.${hi & 0xff}.${(lo >> 8) & 0xff}.${lo & 0xff}`;
      if (isDisallowedIpv4(ipv4)) {
        return true;
      }
    }
  }
  return false;
}

function validatePcUrl(raw: unknown): { ok: true; url: string } | { ok: false; error: string } {
  if (typeof raw !== "string" || raw.trim().length === 0) {
    return { ok: false, error: "pc_url must be a non-empty string" };
  }

  let parsed: URL;
  try {
    parsed = new URL(raw.trim());
  } catch {
    return { ok: false, error: "pc_url is not a valid URL" };
  }

  if (parsed.protocol !== "https:") {
    return { ok: false, error: "pc_url must use https://" };
  }

  if (parsed.username || parsed.password) {
    return { ok: false, error: "pc_url must not contain credentials" };
  }

  if (parsed.search || parsed.hash) {
    return { ok: false, error: "pc_url must not contain query parameters or hash" };
  }

  const host = parsed.hostname.toLowerCase();
  if (!host) {
    return { ok: false, error: "pc_url must include a valid hostname" };
  }

  if (
    host === "localhost" ||
    host.endsWith(".localhost") ||
    host.endsWith(".local") ||
    host.endsWith(".internal")
  ) {
    return { ok: false, error: "pc_url must not point to a local or internal hostname" };
  }

  if (isDisallowedIpv4(host) || isDisallowedIpv6(host)) {
    return { ok: false, error: "pc_url must not point to a private or loopback IP" };
  }

  const cleanPath = parsed.pathname === "/" ? "" : parsed.pathname.replace(/\/+$/, "");
  return { ok: true, url: `${parsed.origin}${cleanPath}` };
}

async function authorizeRouterRequest(request: Request, env: Env): Promise<Response | null> {
  if (typeof env.UPDATE_SECRET !== "string" || env.UPDATE_SECRET.length === 0) {
    return jsonResponse({ ok: false, error: "UPDATE_SECRET is not configured" }, 500);
  }

  const provided = request.headers.get("X-Router-Secret");
  if (!provided) {
    return jsonResponse({ ok: false, error: "Unauthorized" }, 401);
  }

  const valid = await verifySecret(provided, env.UPDATE_SECRET);
  if (!valid) {
    return jsonResponse({ ok: false, error: "Unauthorized" }, 401);
  }

  return null;
}

async function handleRouterControl(request: Request, env: Env, url: URL): Promise<Response> {
  if (url.pathname === "/_router/health") {
    if (request.method !== "GET") {
      return jsonResponse({ ok: false, error: "Method not allowed" }, 405);
    }
    return jsonResponse({ ok: true, service: "ecotek-router" }, 200);
  }

  const authError = await authorizeRouterRequest(request, env);
  if (authError) {
    return authError;
  }

  if (url.pathname === "/_router/register") {
    if (request.method !== "POST") {
      return jsonResponse({ ok: false, error: "Method not allowed" }, 405);
    }

    let payload: unknown;
    try {
      payload = await request.json();
    } catch {
      return jsonResponse({ ok: false, error: "Invalid JSON body" }, 400);
    }

    const rawPcUrl =
      payload !== null && typeof payload === "object" && "pc_url" in payload
        ? (payload as { pc_url: unknown }).pc_url
        : undefined;

    const validation = validatePcUrl(rawPcUrl);
    if (!validation.ok) {
      return jsonResponse({ ok: false, error: validation.error }, 400);
    }

    const previousPcUrl = await env.ROUTER_KV.get(KV_KEY_PC_URL);
    const meta: PcMeta = {
      pc_url: validation.url,
      updated_at: new Date().toISOString(),
    };

    await Promise.all([
      env.ROUTER_KV.put(KV_KEY_PC_URL, validation.url),
      env.ROUTER_KV.put(KV_KEY_PC_META, JSON.stringify(meta)),
    ]);

    await deleteHealthCache(validation.url);
    if (previousPcUrl && previousPcUrl !== validation.url) {
      await deleteHealthCache(previousPcUrl);
    }

    console.log(JSON.stringify({ event: "router_register", pc_url: validation.url, updated_at: meta.updated_at }));
    return jsonResponse({ ok: true, pc_url: validation.url }, 200);
  }

  if (url.pathname === "/_router/unregister") {
    if (request.method !== "POST") {
      return jsonResponse({ ok: false, error: "Method not allowed" }, 405);
    }

    const previousPcUrl = await env.ROUTER_KV.get(KV_KEY_PC_URL);
    await Promise.all([
      env.ROUTER_KV.delete(KV_KEY_PC_URL),
      env.ROUTER_KV.delete(KV_KEY_PC_META),
    ]);

    if (previousPcUrl) {
      await deleteHealthCache(previousPcUrl);
    }

    console.log(JSON.stringify({ event: "router_unregister", cleared: Boolean(previousPcUrl) }));
    return jsonResponse({ ok: true }, 200);
  }

  if (url.pathname === "/_router/status") {
    if (request.method !== "GET") {
      return jsonResponse({ ok: false, error: "Method not allowed" }, 405);
    }

    const pcUrl = await env.ROUTER_KV.get(KV_KEY_PC_URL);
    const renderUrl = getRenderUrl(env);
    return jsonResponse(
      {
        ok: true,
        has_pc_url: Boolean(pcUrl),
        pc_url: pcUrl,
        render_url: renderUrl,
      },
      200
    );
  }

  return jsonResponse({ ok: false, error: "Not found" }, 404);
}

async function probePcHealth(pcUrl: string, timeoutMs: number): Promise<boolean> {
  try {
    const resp = await fetch(`${pcUrl}/healthz`, {
      method: "GET",
      signal: AbortSignal.timeout(timeoutMs),
    });
    const ok = resp.ok;
    await resp.body?.cancel().catch(() => {});
    return ok;
  } catch {
    return false;
  }
}

async function isPcAlive(pcUrl: string): Promise<boolean> {
  const cached = await getCachedHealth(pcUrl);
  if (cached !== null) {
    return cached;
  }

  let alive = await probePcHealth(pcUrl, HEALTH_TIMEOUT_MS);
  if (!alive) {
    alive = await probePcHealth(pcUrl, HEALTH_RETRY_TIMEOUT_MS);
  }

  await setCachedHealth(pcUrl, alive);
  return alive;
}

function buildProxyHeaders(source: Headers, incomingUrl: URL): Headers {
  const headers = new Headers(source);
  headers.delete("host");
  headers.set("x-forwarded-host", incomingUrl.host);
  headers.set("x-forwarded-proto", "https");
  return headers;
}

function buildProxyResponse(upstreamResponse: Response, origin: "pc" | "render"): Response {
  const headers = new Headers(upstreamResponse.headers);
  headers.set("X-EcoTek-Origin", origin);
  return new Response(upstreamResponse.body, {
    status: upstreamResponse.status,
    statusText: upstreamResponse.statusText,
    headers,
  });
}

async function forwardToOrigin(
  targetBaseUrl: string,
  incomingRequest: Request,
  incomingUrl: URL
): Promise<Response> {
  const targetUrl = `${targetBaseUrl}${incomingUrl.pathname}${incomingUrl.search}`;
  const method = incomingRequest.method;
  const hasBody = method !== "GET" && method !== "HEAD" && incomingRequest.body !== null;

  return fetch(targetUrl, {
    method,
    headers: buildProxyHeaders(incomingRequest.headers, incomingUrl),
    body: hasBody ? incomingRequest.body : undefined,
    redirect: "manual",
  });
}

function shouldCloneForFallback(request: Request): boolean {
  if (request.method === "GET" || request.method === "HEAD" || request.body === null) {
    return false;
  }
  const contentLengthHeader = request.headers.get("content-length");
  if (contentLengthHeader === null) {
    return true;
  }
  const parsedLength = Number(contentLengthHeader);
  return Number.isFinite(parsedLength) && parsedLength >= 0 && parsedLength <= MAX_FALLBACK_CLONE_BYTES;
}

function isHtmlNavigationRequest(request: Request): boolean {
  if (request.method !== "GET") {
    return false;
  }
  const accept = request.headers.get("accept") ?? "";
  return accept.toLowerCase().includes("text/html");
}

function renderWakingResponse(): Response {
  return new Response(RENDER_WAKING_HTML, {
    status: 503,
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
      "Retry-After": "4",
      "X-EcoTek-Origin": "render-waking",
    },
  });
}

async function finalizeRenderResponse(request: Request, renderResponse: Response): Promise<Response> {
  if (RENDER_WAKING_STATUSES.has(renderResponse.status) && isHtmlNavigationRequest(request)) {
    await renderResponse.body?.cancel().catch(() => {});
    return renderWakingResponse();
  }
  return buildProxyResponse(renderResponse, "render");
}

async function handleProxy(request: Request, env: Env, ctx: ExecutionContext, url: URL): Promise<Response> {
  const [pcUrl, renderUrl] = [await env.ROUTER_KV.get(KV_KEY_PC_URL), getRenderUrl(env)];

  if (pcUrl && (await isPcAlive(pcUrl))) {
    const canFallbackWithBody = shouldCloneForFallback(request);
    const fallbackRequest = canFallbackWithBody ? request.clone() : null;

    try {
      const pcResponse = await forwardToOrigin(pcUrl, request, url);
      if (!TUNNEL_DEAD_STATUSES.has(pcResponse.status)) {
        if (fallbackRequest?.body) {
          ctx.waitUntil(fallbackRequest.body.cancel().catch(() => {}));
        }
        return buildProxyResponse(pcResponse, "pc");
      }

      await pcResponse.body?.cancel().catch(() => {});
      await deleteHealthCache(pcUrl);
      console.warn(
        JSON.stringify({
          event: "pc_proxy_dead_status",
          status: pcResponse.status,
          path: url.pathname,
        })
      );
    } catch (err) {
      await deleteHealthCache(pcUrl);
      console.warn(
        JSON.stringify({
          event: "pc_proxy_error",
          error: err instanceof Error ? err.message : String(err),
          path: url.pathname,
        })
      );
    }

    const requestForRender = fallbackRequest ?? (request.body === null ? request : null);
    if (!requestForRender) {
      return jsonResponse({ ok: false, error: "Upstream PC failed and large request body cannot be replayed" }, 502);
    }

    const renderResponse = await forwardToOrigin(renderUrl, requestForRender, url);
    return finalizeRenderResponse(request, renderResponse);
  }

  const renderResponse = await forwardToOrigin(renderUrl, request, url);
  return finalizeRenderResponse(request, renderResponse);
}

export default {
  async fetch(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
    const url = new URL(request.url);
    try {
      if (url.pathname.startsWith("/_router/")) {
        return await handleRouterControl(request, env, url);
      }
      return await handleProxy(request, env, ctx, url);
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      console.error(
        JSON.stringify({
          message: "unhandled error",
          error: message,
          method: request.method,
          path: url.pathname,
        })
      );
      return jsonResponse({ ok: false, error: "Internal server error" }, 500);
    }
  },
} satisfies ExportedHandler<Env>;
