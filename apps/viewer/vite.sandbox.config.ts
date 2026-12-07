import { defineConfig } from "vite";

// One self-contained script, dist/vendor/three-sandbox.js, which the daemon places inside built pages.
export default defineConfig({
  publicDir: false,
  build: {
    outDir: "dist/vendor",
    emptyOutDir: false,
    chunkSizeWarningLimit: 1200,
    lib: { entry: "src/sandbox/three.js", formats: ["iife"], name: "SandboxThree", fileName: () => "three-sandbox.js" },
  },
});
