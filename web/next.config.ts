import type { NextConfig } from "next";

// Production: static export served by FastAPI (`nps serve`) on one port, fully offline.
// Development (`npm run dev`): proxy /api to the local API on :8000.
const isDev = process.env.NODE_ENV === "development";

const nextConfig: NextConfig = {
  output: isDev ? undefined : "export",
  trailingSlash: false,
  ...(isDev
    ? { async rewrites() { return [{ source: "/api/:path*", destination: "http://127.0.0.1:8000/api/:path*" }]; } }
    : {}),
};

export default nextConfig;
