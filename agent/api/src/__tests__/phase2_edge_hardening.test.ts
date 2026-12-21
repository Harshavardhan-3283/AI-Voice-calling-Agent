import { describe, it, expect, afterAll } from "vitest";
import request from "supertest";
import app from "../app";
import { config } from "../config";
import { pool } from "../db/index";

describe("Phase 2 H-08 / M-04: Helmet headers, restricted CORS & payload caps", () => {
  afterAll(async () => {
    await pool.end();
  });

  it("sets Helmet security headers on HTTP responses", async () => {
    const res = await request(app).get("/health");
    expect(res.headers["x-content-type-options"]).toBe("nosniff");
    expect(res.headers["x-frame-options"]).toBe("DENY");
  });

  it("denies arbitrary cross-origin CORS headers and honors ALLOWED_ORIGINS", async () => {
    const evil = await request(app)
      .get("/health")
      .set("Origin", "https://evil-attacker.example");
    expect(evil.headers["access-control-allow-origin"]).toBeUndefined();

    config.allowedOrigins.push("https://trusted-crm.example");
    try {
      const ok = await request(app)
        .get("/health")
        .set("Origin", "https://trusted-crm.example");
      expect(ok.headers["access-control-allow-origin"]).toBe("https://trusted-crm.example");
    } finally {
      const idx = config.allowedOrigins.indexOf("https://trusted-crm.example");
      if (idx >= 0) config.allowedOrigins.splice(idx, 1);
    }
  });

  it("rejects JSON bodies exceeding 256kb limit with 413", async () => {
    const bigJson = JSON.stringify({ data: "x".repeat(300 * 1024) });
    const res = await request(app)
      .post("/leads")
      .set("Content-Type", "application/json")
      .send(bigJson);
    expect(res.status).toBe(413);
  });
});
