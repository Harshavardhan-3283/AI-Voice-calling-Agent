import { execSync } from "child_process";
import path from "path";
import dotenv from "dotenv";

export default async function globalSetup() {
  process.env.NODE_ENV = "test";

  // Load environment
  const rootEnv = path.resolve(process.cwd(), "../.env");
  dotenv.config({ path: rootEnv });

  const testDbUrl =
    process.env.TEST_DATABASE_URL ||
    "postgresql://postgres:postgres@localhost:5434/voice_agent_test";

  process.env.DATABASE_URL = testDbUrl;

  console.log(`\n[Test Setup] Ensuring test database is migrated at: ${testDbUrl}`);

  try {
    // Run migrations on test database
    execSync(`DATABASE_URL="${testDbUrl}" npx node-pg-migrate up`, {
      stdio: "pipe",
      cwd: path.resolve(__dirname, "../.."),
    });
    console.log("[Test Setup] Test database migrations applied successfully.");
  } catch (err: any) {
    console.error("[Test Setup] Failed to run migrations on test database:", err.message);
    throw err;
  }
}
