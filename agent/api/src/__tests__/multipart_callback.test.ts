import { describe, it, expect, beforeAll, afterAll } from "vitest";
import request from "supertest";
import app from "../app";
import { query, pool } from "../db/index";
import { redis } from "../db/redis";
import { seed } from "../db/seed";
import { config } from "../config";
import { parseMultipartFields } from "../utils/multipart";

describe("T2: multipart/form-data status callbacks", () => {
  beforeAll(async () => {
    await seed();
  });
  afterAll(async () => {
    await pool.end();
    redis.disconnect();
  });

  it("parses text fields and ignores file parts", () => {
    const b = "XyZ";
    const body = Buffer.from(
      `--${b}\r\nContent-Disposition: form-data; name="CallSid"\r\n\r\nabc123\r\n` +
        `--${b}\r\nContent-Disposition: form-data; name="Status"\r\n\r\ncompleted\r\n` +
        `--${b}\r\nContent-Disposition: form-data; name="f"; filename="x.bin"\r\n\r\nBINARY\r\n--${b}--\r\n`
    );
    expect(parseMultipartFields(body, `multipart/form-data; boundary=${b}`)).toEqual({
      CallSid: "abc123",
      Status: "completed",
    });
    expect(parseMultipartFields(body, "multipart/form-data")).toEqual({});
  });

  it("a multipart Exotel callback updates the call (previously an empty body -> 400)", async () => {
    const sid = `mp_${Date.now()}`;
    const lead = (
      await query("INSERT INTO leads (tenant_id, name, phone_e164) VALUES ($1, 'MP', '+919000077777') RETURNING id", [
        config.defaultTenantId,
      ])
    ).rows[0];
    const call = (
      await query(
        "INSERT INTO calls (tenant_id, lead_id, status, provider_call_id, direction) VALUES ($1, $2, 'answered', $3, 'outbound') RETURNING id",
        [config.defaultTenantId, lead.id, sid]
      )
    ).rows[0];
    const res = await request(app)
      .post(`/webhooks/telephony/status?secret=${encodeURIComponent(config.telephonyWebhookSecret)}`)
      .field("CallSid", sid)
      .field("Status", "completed")
      .field("ConversationDuration", "42")
      .field("CustomField", call.id);
    expect(res.status).toBe(200);
    const row = (await query("SELECT status, duration_seconds FROM calls WHERE id = $1", [call.id])).rows[0];
    expect(row.status).toBe("completed");
    expect(row.duration_seconds).toBe(42);
  });
});
