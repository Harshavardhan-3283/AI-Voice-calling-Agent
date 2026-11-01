import { defineConfig } from "vitest/config";
import path from "path";

export default defineConfig({
  test: {
    include: ["src/**/*.test.ts"],
    exclude: ["dist/**", "node_modules/**"],
    globalSetup: [path.resolve(__dirname, "src/__tests__/globalSetup.ts")],
    fileParallelism: false, // Run test files sequentially to avoid db table locking
    // Safety rules on in every test run, whatever agent/.env says (dotenv does not override these)
    env: { ENFORCE_CALLING_HOURS: "true", ENFORCE_DUPLICATE_CHECKS: "true" },
  },
});
