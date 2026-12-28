import type { NextRequest } from "next/server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

async function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  if (!/^\/api\/(?:v1|health)\/[a-zA-Z0-9/-]+$/.test(pathname)) {
    return new Response(null, { status: 404 });
  }
  const origin = request.headers.get("origin");
  if (
    origin &&
    (origin === "null" || new URL(origin).host !== request.headers.get("host"))
  ) {
    return new Response(null, { status: 403 });
  }
  const root = process.env.API_URL ?? "http://127.0.0.1:8000";
  const url = new URL(
    pathname.startsWith("/api/health/") ? pathname.slice(4) : pathname,
    root,
  );
  url.search = search;
  const headers = new Headers();
  for (const key of [
    "content-type",
    "content-length",
    "x-csrf-token",
    "idempotency-key",
    "last-event-id",
    "range",
    "accept",
    "authorization",
  ]) {
    const value = request.headers.get(key);
    if (value) headers.set(key, value);
  }
  const cookie =
    request.cookies.get("__Host-doclens") ?? request.cookies.get("doclens");
  if (cookie) headers.set("cookie", cookie.name + "=" + cookie.value);
  const init: RequestInit & { duplex: "half" } = {
    headers,
    method: request.method,
    cache: "no-store",
    redirect: "error",
    signal: request.signal,
    body: request.body,
    duplex: "half",
  };
  try {
    const result = await fetch(url, init);
    const output = new Headers({
      "cache-control": "no-store",
      "x-content-type-options": "nosniff",
    });
    for (const key of [
      "content-type",
      "content-disposition",
      "content-security-policy",
      "content-range",
      "accept-ranges",
      "x-request-id",
      "retry-after",
      "x-accel-buffering",
    ]) {
      const value = result.headers.get(key);
      if (value) output.set(key, value);
    }
    for (const value of result.headers.getSetCookie())
      output.append("set-cookie", value);
    return new Response(result.body, {
      status: result.status,
      headers: output,
    });
  } catch {
    return Response.json(
      {
        error: {
          message: "The DocLens API is unavailable. Check service status.",
        },
      },
      { status: 503 },
    );
  }
}
export { proxy as GET, proxy as POST, proxy as PATCH, proxy as DELETE };
