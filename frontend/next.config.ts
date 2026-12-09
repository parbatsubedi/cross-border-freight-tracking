import type { NextConfig } from "next";

// Browser requests go to /api/v1 on the Next.js origin and are proxied to FastAPI.
// This avoids CORS, and lets the driver app run over HTTPS (needed for phone GPS) without
// mixed-content errors. WebSockets connect to the backend directly (see src/lib/ws.ts).
const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // The dev-mode badge sits bottom-left, on top of the sidebar's language switcher and logout button.
  devIndicators: false,
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${BACKEND_URL}/api/v1/:path*` }];
  },
};

export default nextConfig;
