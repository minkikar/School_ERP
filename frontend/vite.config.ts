import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const api = process.env.API_PROXY ?? "http://localhost:4301";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 4300,
    strictPort: true,
    // Bind mounts from Windows don't send change events into the container, so files are polled gently.
    watch: { usePolling: true, interval: 1200, binaryInterval: 5000 },
    // One origin for the browser: cookies stay SameSite=Strict and no CORS is needed.
    proxy: { "/api": { target: api, changeOrigin: false } },
  },
  build: { target: "es2023", chunkSizeWarningLimit: 700 },
});
