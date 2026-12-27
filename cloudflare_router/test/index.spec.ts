/// <reference types="@cloudflare/vitest-plugin/types" />
import { env, exports } from "cloudflare:workers";
import { afterEach, describe, expect, it, vi } from "vitest";

const SECRET = "test-router-secret";
const PC_URL = "https://ecotek-pc-tunnel.trycloudflare.com";
const RENDER_URL = "https://ecotek-cloud-phone.onrender.com";

type FetchRouteHandler = (url: URL, init?: RequestInit) => Response | Promise<Response>;

function mockOutboundFetch(routes: Record<string, FetchRouteHandler>) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const reqUrl = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url);
    const method = (init?.method ?? (input instanceof Request ? input.method : "GET")).toUpperCase();
    const key = `${method} ${reqUrl.origin}${reqUrl.pathname}${reqUrl.search}`;
    const handler = routes[key];
    if (!handler) {
      throw new Error(`Unexpected outbound fetch in test: ${key}`);
    }
    return handler(reqUrl, init);
  });
}

describe("ecotek-router", () => {
  afterEach(async () => {
    vi.restoreAllMocks();
    await env.ROUTER_KV.delete("pc_url");
    await env.ROUTER_KV.delete("pc_meta");
    await caches.default.delete(`https://health.ecotek-router.internal/?u=${encodeURIComponent(PC_URL)}`);
  });

  it("GET /_router/health returns 200 without leaking internal URLs", async () => {
    const res = await exports.default.fetch("https://router.example.com/_router/health");
    expect(res.status).toBe(200);
    const data = await res.json();
    expect(data).toEqual({ ok: true, service: "ecotek-router" });
  });

  it("POST /_router/register rejects missing or wrong secret with 401", async () => {
    const missingRes = await exports.default.fetch("https://router.example.com/_router/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pc_url: PC_URL }),
    });
    expect(missingRes.status).toBe(401);

    const wrongRes = await exports.default.fetch("https://router.example.com/_router/register", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Router-Secret": "wrong-secret",
      },
      body: JSON.stringify({ pc_url: PC_URL }),
    });
    expect(wrongRes.status).toBe(401);
  });

  it("POST /_router/register rejects non-https, localhost, and private IPs", async () => {
    const badUrls = [
      "http://example.trycloudflare.com",
      "https://localhost:8080",
      "https://127.0.0.1:8080",
      "https://192.168.1.10",
      "https://10.0.0.5",
      "https://[::1]",
    ];

    for (const badUrl of badUrls) {
      const res = await exports.default.fetch("https://router.example.com/_router/register", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Router-Secret": SECRET,
        },
        body: JSON.stringify({ pc_url: badUrl }),
      });
      expect(res.status).toBe(400);
    }
  });

  it("POST /_router/register stores pc_url and pc_meta in KV, and /_router/status returns it", async () => {
    const res = await exports.default.fetch("https://router.example.com/_router/register", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Router-Secret": SECRET,
      },
      body: JSON.stringify({ pc_url: `${PC_URL}/` }),
    });

    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ ok: true, pc_url: PC_URL });
    expect(await env.ROUTER_KV.get("pc_url")).toBe(PC_URL);

    const metaRaw = await env.ROUTER_KV.get("pc_meta");
    expect(metaRaw).not.toBeNull();
    const meta = JSON.parse(metaRaw!);
    expect(meta.pc_url).toBe(PC_URL);
    expect(typeof meta.updated_at).toBe("string");

    const unauthStatus = await exports.default.fetch("https://router.example.com/_router/status");
    expect(unauthStatus.status).toBe(401);

    const statusRes = await exports.default.fetch("https://router.example.com/_router/status", {
      headers: { "X-Router-Secret": SECRET },
    });
    expect(statusRes.status).toBe(200);
    expect(await statusRes.json()).toEqual({
      ok: true,
      has_pc_url: true,
      pc_url: PC_URL,
      render_url: RENDER_URL,
    });
  });

  it("POST /_router/unregister clears pc_url from KV", async () => {
    await env.ROUTER_KV.put("pc_url", PC_URL);
    await env.ROUTER_KV.put("pc_meta", JSON.stringify({ pc_url: PC_URL, updated_at: "2026-12-27T00:00:00.000Z" }));

    const res = await exports.default.fetch("https://router.example.com/_router/unregister", {
      method: "POST",
      headers: { "X-Router-Secret": SECRET },
    });

    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ ok: true });
    expect(await env.ROUTER_KV.get("pc_url")).toBeNull();
  });

  it("proxies to Render when pc_url is absent", async () => {
    mockOutboundFetch({
      [`GET ${RENDER_URL}/api/ping?x=1`]: () =>
        new Response(JSON.stringify({ origin: "render" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
    });

    const res = await exports.default.fetch("https://router.example.com/api/ping?x=1");
    expect(res.status).toBe(200);
    expect(res.headers.get("X-EcoTek-Origin")).toBe("render");
    expect(await res.json()).toEqual({ origin: "render" });
  });

  it("proxies to Render when pc_url /healthz fails", async () => {
    await env.ROUTER_KV.put("pc_url", PC_URL);

    mockOutboundFetch({
      [`GET ${PC_URL}/healthz`]: () => new Response("down", { status: 503 }),
      [`GET ${RENDER_URL}/dashboard`]: () => new Response("render-dashboard", { status: 200 }),
    });

    const res = await exports.default.fetch("https://router.example.com/dashboard");
    expect(res.status).toBe(200);
    expect(res.headers.get("X-EcoTek-Origin")).toBe("render");
    expect(await res.text()).toBe("render-dashboard");
  });

  it("proxies to PC when pc_url /healthz returns 200 and preserves headers/redirects", async () => {
    await env.ROUTER_KV.put("pc_url", PC_URL);

    mockOutboundFetch({
      [`GET ${PC_URL}/healthz`]: () => new Response("ok", { status: 200 }),
      [`GET ${PC_URL}/login`]: (_url, init) => {
        const headers = new Headers(init?.headers);
        expect(headers.get("x-forwarded-host")).toBe("router.example.com");
        expect(headers.get("x-forwarded-proto")).toBe("https");
        expect(headers.has("host")).toBe(false);

        const respHeaders = new Headers();
        respHeaders.set("Location", "/home");
        respHeaders.append("Set-Cookie", "sid=abc123; Path=/; HttpOnly");
        return new Response(null, { status: 302, headers: respHeaders });
      },
    });

    const res = await exports.default.fetch("https://router.example.com/login", {
      redirect: "manual",
    });
    expect(res.status).toBe(302);
    expect(res.headers.get("X-EcoTek-Origin")).toBe("pc");
    expect(res.headers.get("Location")).toBe("/home");
    expect(res.headers.get("Set-Cookie")).toContain("sid=abc123");
  });

  it("falls back to Render when PC proxy returns 502 and replays body", async () => {
    await env.ROUTER_KV.put("pc_url", PC_URL);

    mockOutboundFetch({
      [`GET ${PC_URL}/healthz`]: () => new Response("ok", { status: 200 }),
      [`POST ${PC_URL}/submit`]: async (_url, init) => {
        const text = await new Response(init?.body).text();
        expect(text).toBe("hello=world");
        return new Response("bad gateway", { status: 502 });
      },
      [`POST ${RENDER_URL}/submit`]: async (_url, init) => {
        const text = await new Response(init?.body).text();
        expect(text).toBe("hello=world");
        return new Response("render-ok", { status: 200 });
      },
    });

    const res = await exports.default.fetch("https://router.example.com/submit", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: "hello=world",
    });

    expect(res.status).toBe(200);
    expect(res.headers.get("X-EcoTek-Origin")).toBe("render");
    expect(await res.text()).toBe("render-ok");
  });

  it("retries /healthz once and keeps routing to PC when second attempt succeeds", async () => {
    await env.ROUTER_KV.put("pc_url", PC_URL);

    let probeAttempts = 0;
    mockOutboundFetch({
      [`GET ${PC_URL}/healthz`]: () => {
        probeAttempts += 1;
        if (probeAttempts === 1) {
          throw new Error("Transient timeout");
        }
        return new Response("ok", { status: 200 });
      },
      [`GET ${PC_URL}/api/status`]: () =>
        new Response(JSON.stringify({ origin: "pc" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
    });

    const res = await exports.default.fetch("https://router.example.com/api/status");
    expect(probeAttempts).toBe(2);
    expect(res.status).toBe(200);
    expect(res.headers.get("X-EcoTek-Origin")).toBe("pc");
    expect(await res.json()).toEqual({ origin: "pc" });
  });

  it("returns friendly auto-refreshing 503 Vietnamese waking page when Render returns 502 on HTML GET", async () => {
    mockOutboundFetch({
      [`GET ${RENDER_URL}/`]: () => new Response("Bad Gateway", { status: 502 }),
    });

    const res = await exports.default.fetch("https://router.example.com/", {
      method: "GET",
      headers: {
        Accept: "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
      },
    });

    expect(res.status).toBe(503);
    expect(res.headers.get("Content-Type")).toBe("text/html; charset=utf-8");
    expect(res.headers.get("Cache-Control")).toBe("no-store");
    expect(res.headers.get("Retry-After")).toBe("4");
    expect(res.headers.get("X-EcoTek-Origin")).toBe("render-waking");

    const html = await res.text();
    expect(html).toContain('<meta http-equiv="refresh" content="4">');
    expect(html).toContain("⏳ Đang đánh thức máy chủ dự phòng Render...");
    expect(html).toContain("Máy tính đang ngoại tuyến. Hệ thống đang tự động khởi động Render và sẽ tự tải lại sau 4 giây.");
    expect(html).toContain("Tải lại ngay");
  });

  it("preserves raw upstream status from Render for non-HTML API requests", async () => {
    mockOutboundFetch({
      [`GET ${RENDER_URL}/api/ping`]: () =>
        new Response(JSON.stringify({ error: "bad gateway" }), {
          status: 502,
          headers: { "Content-Type": "application/json" },
        }),
    });

    const res = await exports.default.fetch("https://router.example.com/api/ping", {
      method: "GET",
      headers: { Accept: "application/json" },
    });

    expect(res.status).toBe(502);
    expect(res.headers.get("X-EcoTek-Origin")).toBe("render");
    expect(await res.json()).toEqual({ error: "bad gateway" });
  });
});
