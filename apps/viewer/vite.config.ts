import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Served by the daemon itself: its Host, Origin and CSP checks expect one local origin.
// assetsInlineLimit 0 keeps fonts and models as files, because the CSP allows no data: scripts or fonts.
export default defineConfig({
  plugins: [react()],
  build: { assetsInlineLimit: 0, chunkSizeWarningLimit: 1200, modulePreload: { polyfill: false } },
});
