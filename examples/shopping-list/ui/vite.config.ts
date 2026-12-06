import { fileURLToPath, URL } from "node:url";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// The project's API under /api, so that the screens and the server share an origin.
// SIC_API is where it runs: the screens' gate starts it through the driver (docs/screens.md).
const api = process.env.SIC_API ?? "http://127.0.0.1:8091";
const proxy = { "/api": { target: api, rewrite: (p: string) => p.replace(/^\/api/, "") } };

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: { proxy },
  preview: { proxy },
});
