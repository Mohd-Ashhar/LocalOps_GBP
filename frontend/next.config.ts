import type { NextConfig } from "next";

const config: NextConfig = {
  // The Docker image sets this to get a small self-contained server.
  output: process.env.STANDALONE ? "standalone" : undefined,
  poweredByHeader: false,
  headers: async () => [
    {
      source: "/:path*",
      headers: [
        { key: "X-Frame-Options", value: "DENY" },
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "Referrer-Policy", value: "same-origin" },
      ],
    },
  ],
};

export default config;
