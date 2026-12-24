import { NextResponse, type NextRequest } from "next/server";

/** Sends /api calls to the API. The address is read when the server runs, so one build works anywhere. */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  return NextResponse.rewrite(new URL(pathname + search, process.env.API_URL ?? "http://127.0.0.1:8000"));
}

export const config = { matcher: "/api/:path*" };
