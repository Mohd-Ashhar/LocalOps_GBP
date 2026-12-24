import { NextResponse, type NextRequest } from "next/server";

/** Sends /api calls to the API, and gives every page a policy that only lets our own scripts run. */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  if (pathname.startsWith("/api/")) {
    // The address is read when the server runs, so one build works anywhere.
    return NextResponse.rewrite(new URL(pathname + search, process.env.API_URL ?? "http://127.0.0.1:8000"));
  }
  const policy = contentPolicy(btoa(crypto.randomUUID()));
  const headers = new Headers(request.headers);
  headers.set("Content-Security-Policy", policy); // Next.js finds the nonce here and adds it to its scripts.
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", policy);
  return response;
}

function contentPolicy(nonce: string): string {
  const development = process.env.NODE_ENV === "development" ? " 'unsafe-eval'" : ""; // React's debugging needs it.
  return [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${development}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}

export const config = { matcher: ["/api/:path*", "/((?!_next/|icon.svg).*)"] };
