/** Resolve the local API against the same host the browser used for the frontend.
 * This keeps localhost and 127.0.0.1 session cookies same-site during development.
 * Production deployments should set NEXT_PUBLIC_API_URL explicitly.
 */
const configuredApi = process.env.NEXT_PUBLIC_API_URL?.trim().replace(/\/$/, "");
const browserHost = typeof window === "undefined" ? "localhost" : window.location.hostname;
const browserProtocol = typeof window === "undefined" ? "http:" : window.location.protocol;

export const API = configuredApi || `${browserProtocol}//${browserHost}:8000`;
