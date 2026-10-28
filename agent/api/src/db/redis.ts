import Redis from "ioredis";
import { config } from "../config";

export const redis = new Redis(config.redisUrl, {
  maxRetriesPerRequest: null,
  lazyConnect: true,
  enableReadyCheck: true,
});

redis.on("error", (err) => {
  // Avoid crashing app on transient redis connection errors
  console.warn("[Redis Warning]", err.message);
});

/**
 * Health check ping for Redis.
 */
export async function pingRedis(): Promise<boolean> {
  try {
    if (redis.status !== "ready" && redis.status !== "connecting") {
      await redis.connect().catch(() => {});
    }
    const pong = await redis.ping();
    return pong === "PONG";
  } catch (err) {
    console.error("[Redis Ping Failed]", err);
    return false;
  }
}
