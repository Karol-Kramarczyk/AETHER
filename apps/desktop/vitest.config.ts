import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  // CfopTrainer.test.tsx reads the code packed into the extension, which lives in scripts/.
  server: { fs: { allow: ["../.."] } },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    // theme.test.ts reads the real tokens; other tests do not load any styles.
    css: { include: [/index\.css/] },
  },
});
