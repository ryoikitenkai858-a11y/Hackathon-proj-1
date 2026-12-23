import type { NextConfig } from "next";
import withSerwist from "@serwist/next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // Proxy API calls to the FastAPI backend — browser never needs localhost.
  async rewrites() {
    const apiBase =
      process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
    return [
      {
        source: "/api/:path*",
        destination: `${apiBase}/api/:path*`,
      },
    ];
  },
};

// Serwist (spec §11.5) — injectManifest: we author src/sw.ts, which is
// compiled into /sw.js and auto-registered in production builds.
export default withSerwist({
  swSrc: "src/sw.ts",
  // Must live under public/ so `next start` (and Vercel) serve it at /sw.js
  swDest: "public/sw.js",
  register: true,
  disable: process.env.NODE_ENV === "development",
})(nextConfig);
