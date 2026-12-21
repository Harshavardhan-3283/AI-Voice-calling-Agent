import { execFileSync } from "child_process";
import fs from "fs";
import path from "path";
import dotenv from "dotenv";
import { Client } from "pg";

async function ensureTestDatabaseExists(testDbUrl: string) {
  const parsed = new URL(testDbUrl);
  const dbName = parsed.pathname.replace(/^\//, "");
  if (!dbName || !/^[a-zA-Z0-9_]+$/.test(dbName)) {
    throw new Error(`Invalid test database name: ${dbName}`);
  }
  const adminUrl = new URL(testDbUrl);
  adminUrl.pathname = "/postgres";

  const client = new Client({ connectionString: adminUrl.toString() });
  await client.connect();
  try {
    const res = await client.query("SELECT 1 FROM pg_database WHERE datname = $1", [dbName]);
    if (res.rowCount === 0) {
      await client.query(`CREATE DATABASE "${dbName}"`);
      console.log(`[Test Setup] Created isolated test database: ${dbName}`);
    }
  } finally {
    await client.end();
  }
}

export default async function globalSetup() {
  process.env.NODE_ENV = "test";
  process.env.API_KEY_FOR_WEBHOOKS ||= "test-only-webhook-key";
  process.env.INTERNAL_API_TOKEN ||= "test-only-internal-token";
  process.env.TELEPHONY_WEBHOOK_SECRET ||= "test-only-telephony-token";
  process.env.VOICE_WEBHOOK_SECRET ||= "test-only-voice-webhook-secret";

  // Load environment
  const rootEnv = path.resolve(process.cwd(), "../.env");
  dotenv.config({ path: rootEnv });

  const testDbUrl =
    process.env.TEST_DATABASE_URL ||
    "postgresql://postgres:postgres@localhost:5434/voice_agent_test";

  process.env.DATABASE_URL = testDbUrl;

  const redactedUrl = testDbUrl.replace(/:[^:@]+@/, ":****@");
  console.log(`\n[Test Setup] Ensuring test database is migrated at: ${redactedUrl}`);

  try {
    await ensureTestDatabaseExists(testDbUrl);
    const apiRoot = path.resolve(__dirname, "../..");
    const localMigrateBin = path.resolve(apiRoot, "node_modules/node-pg-migrate/bin/node-pg-migrate.js");
    const env = { ...process.env, DATABASE_URL: testDbUrl };

    if (fs.existsSync(localMigrateBin)) {
      execFileSync(process.execPath, [localMigrateBin, "up"], {
        stdio: "pipe",
        cwd: apiRoot,
        env,
      });
    } else {
      execFileSync(process.platform === "win32" ? "npx.cmd" : "npx", ["node-pg-migrate", "up"], {
        stdio: "pipe",
        cwd: apiRoot,
        env,
        shell: process.platform === "win32",
      });
    }
    console.log("[Test Setup] Test database migrations applied successfully.");
  } catch (err: any) {
    console.error("[Test Setup] Failed to run migrations on test database:", err.message);
    throw err;
  }
}
