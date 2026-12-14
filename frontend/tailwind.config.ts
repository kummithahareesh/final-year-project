import type { Config } from "tailwindcss";
const config: Config = { content: ["./src/**/*.{ts,tsx}"], theme: { extend: { colors: { ink: "#101b2b", teal: "#44d6bd" } } }, plugins: [] };
export default config;
