import { defineConfig } from "vitest/config";

export default defineConfig({
  root: process.cwd(),
  test: { environment: "jsdom", globals: true, include: ["src/**/*.test.{ts,tsx}"] },
});
