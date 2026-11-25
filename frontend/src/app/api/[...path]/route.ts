import { NextRequest } from "next/server";

// Same-origin proxy to the FastAPI backend. Keeps the refresh-token cookie first-party and lets
// BACKEND_URL be configured at runtime (no rebuild needed per environment).
export const dynamic = "force-dynamic";

const BACKEND_URL = (process.env.BACKEND_URL ?? "http://localhost:8000").replace(/\/$/, "");
// Hop-by-hop headers (and "expect", which Node's fetch rejects) must not be forwarded.
const STRIPPED_REQUEST_HEADERS = [
  "connection",
  "keep-alive",
  "transfer-encoding",
  "upgrade",
  "host",
  "content-length",
  "expect",
  "te",
  "trailer",
  "proxy-authorization",
  "proxy-connection",
];
const STRIPPED_RESPONSE_HEADERS = ["content-encoding", "content-length", "transfer-encoding", "connection"];

async function proxy(req: NextRequest, context: { params: Promise<{ path: string[] }> }): Promise<Response> {
  const { path } = await context.params;
  const incoming = new URL(req.url);
  const target = `${BACKEND_URL}/api/${path.map(encodeURIComponent).join("/")}${incoming.search}`;

  const headers = new Headers(req.headers);
  STRIPPED_REQUEST_HEADERS.forEach((h) => headers.delete(h));
  headers.set("x-forwarded-host", incoming.host);
  headers.set("x-forwarded-proto", incoming.protocol.replace(":", ""));

  const init: RequestInit = { method: req.method, headers, redirect: "manual", cache: "no-store" };
  if (!["GET", "HEAD"].includes(req.method)) {
    init.body = await req.arrayBuffer();
  }

  let upstream: Response;
  try {
    upstream = await fetch(target, init);
  } catch (error) {
    console.error(`API proxy request to ${target} failed`, error);
    return Response.json(
      { error: { code: "backend_unavailable", message: "API is unreachable" } },
      { status: 503 },
    );
  }

  const responseHeaders = new Headers(upstream.headers);
  STRIPPED_RESPONSE_HEADERS.forEach((h) => responseHeaders.delete(h));
  const body = [204, 304].includes(upstream.status) ? null : upstream.body;
  return new Response(body, { status: upstream.status, headers: responseHeaders });
}

export { proxy as GET, proxy as POST, proxy as PATCH, proxy as PUT, proxy as DELETE };
