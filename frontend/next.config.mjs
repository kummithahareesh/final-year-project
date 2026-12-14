/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // The app is opened with 127.0.0.1 during local development; allow Next's
  // client runtime and HMR requests from that same local origin.
  allowedDevOrigins: ["127.0.0.1"],
  // One build worker avoids parallel directory creation races on Windows/OneDrive.
  experimental: { cpus: 1 },
  // Keep production builds isolated from a concurrently running Windows dev server.
  distDir: process.env.NEXT_DIST_DIR || (process.env.NODE_ENV === "production" ? ".next-build" : ".next"),
};
export default nextConfig;
