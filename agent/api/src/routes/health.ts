import { Router, Request, Response } from "express";
import { pingPostgres } from "../db/index";
import { pingRedis } from "../db/redis";

const router = Router();

/**
 * GET /health
 * Performs live ping checks on PostgreSQL and Redis.
 */
router.get("/", async (_req: Request, res: Response) => {
  const [postgresHealthy, redisHealthy] = await Promise.all([
    pingPostgres(),
    pingRedis(),
  ]);

  const allHealthy = postgresHealthy && redisHealthy;
  const status = allHealthy ? "ok" : "degraded";
  const statusCode = allHealthy ? 200 : 503;

  res.status(statusCode).json({
    status,
    service: "voice-agent-api",
    timestamp: new Date().toISOString(),
    services: {
      postgres: postgresHealthy ? "up" : "down",
      redis: redisHealthy ? "up" : "down",
    },
  });
});

export default router;
