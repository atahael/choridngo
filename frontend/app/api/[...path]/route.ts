import { NextRequest } from "next/server";
export const runtime = "nodejs";
export const dynamic = "force-dynamic";
const MAX_BODY = process.env.VERCEL ? 4 * 1024 * 1024 : 101 * 1024 * 1024;
async function proxy(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
) {
  const { path } = await context.params;
  if (path.some((p) => !p || p === "." || p === ".." || /[\\/\x00]/.test(p)))
    return Response.json({ detail: "Invalid API path." }, { status: 400 });
  const origin = request.headers.get("origin");
  const host = request.headers.get("host");
  let publicOrigin = request.nextUrl.origin;
  try {
    if (host)
      publicOrigin = new URL(request.nextUrl.protocol + "//" + host).origin;
    if (origin) {
      const parsed = new URL(origin);
      if (
        !["http:", "https:"].includes(parsed.protocol) ||
        parsed.host !== host
      )
        return Response.json(
          { detail: "Cross-origin request rejected." },
          { status: 403 },
        );
      publicOrigin = parsed.origin;
    }
  } catch {
    return Response.json(
      { detail: "Invalid request origin." },
      { status: 400 },
    );
  }
  if (Number(request.headers.get("content-length") || 0) > MAX_BODY)
    return Response.json(
      { detail: "This request is too large. Use the audio upload form for recordings." },
      { status: 413 },
    );
  const base = new URL(process.env.BACKEND_URL || "http://127.0.0.1:8000");
  const url = new URL("/api/" + path.map(encodeURIComponent).join("/"), base);
  url.search = request.nextUrl.search;
  const headers = new Headers();
  for (const key of [
    "content-type",
    "cookie",
    "range",
    "if-range",
    "accept",
    "sec-fetch-site",
    "authorization",
  ]) {
    const v = request.headers.get(key);
    if (v) headers.set(key, v);
  }
  // The backend checks the public origin; never accept a visitor-supplied forwarded origin.
  headers.set("origin", publicOrigin);
  const controller = new AbortController();
  const timeout = setTimeout(
    () => controller.abort(),
    process.env.VERCEL ? 25_000 : 120_000,
  );
  try {
    let body: Uint8Array | undefined;
    if (!["GET", "HEAD"].includes(request.method) && request.body) {
      let bytes = 0;
      const chunks: Uint8Array[] = [];
      const reader = request.body.getReader();
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        bytes += value.byteLength;
        if (bytes > MAX_BODY) {
          await reader.cancel();
          return Response.json(
            { detail: "This request is too large. Use the audio upload form for recordings." },
            { status: 413 },
          );
        }
        chunks.push(value);
      }
      body = new Uint8Array(bytes);
      let position = 0;
      for (const chunk of chunks) {
        body.set(chunk, position);
        position += chunk.byteLength;
      }
    }
    if (!["GET", "HEAD"].includes(request.method))
      headers.set("content-length", String(body?.byteLength || 0));
    const options: RequestInit = {
      method: request.method,
      headers,
      body: body as BodyInit | undefined,
      redirect: "manual",
      signal: controller.signal,
      cache: "no-store",
    };
    const upstream = await fetch(url, options);
    const responseHeaders = new Headers();
    for (const key of [
      "content-type",
      "content-disposition",
      "content-length",
      "content-range",
      "accept-ranges",
      "retry-after",
      "location",
      "x-request-id",
    ]) {
      const v = upstream.headers.get(key);
      if (v) responseHeaders.set(key, v);
    }
    for (const cookie of upstream.headers.getSetCookie())
      responseHeaders.append("set-cookie", cookie);
    responseHeaders.set("cache-control", "private, no-store");
    return new Response(upstream.body, {
      status: upstream.status,
      headers: responseHeaders,
    });
  } catch {
    return Response.json(
      {
        detail:
          "The analysis service is unavailable. Please try again shortly.",
      },
      { status: 503 },
    );
  } finally {
    clearTimeout(timeout);
  }
}
export {
  proxy as GET,
  proxy as POST,
  proxy as PATCH,
  proxy as DELETE,
  proxy as HEAD,
  proxy as OPTIONS,
};
