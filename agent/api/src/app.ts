import express, { Request, Response } from "express";
import cors from "cors";
import helmet from "helmet";
import { rateLimit } from "express-rate-limit";
import { config } from "./config";
import healthRouter from "./routes/health";
import webhooksRouter from "./routes/webhooks";
import leadsRouter from "./routes/leads";
import callsRouter from "./routes/calls";
import internalRouter from "./routes/internal";
import dncRouter from "./routes/dnc";
import crmRouter from "./routes/crm";
import vobizRouter from "./routes/vobiz";
import serviceRouter from "./routes/service";
import { errorHandler } from "./middleware/errorHandler";
import { requireInternalToken } from "./middleware/auth";
import { listCallbacks } from "./services/callService";
import { ListCallbacksQuerySchema } from "./schemas/index";

export const app = express();

app.use(
  helmet({
    contentSecurityPolicy: {
      directives: {
        defaultSrc: ["'none'"],
        frameAncestors: ["'none'"],
      },
    },
    frameguard: { action: "deny" },
  })
);

// CRM service API: server-to-server only, mounted before CORS so browsers never get CORS headers for it.
app.use("/service", express.json({ limit: "256kb" }), serviceRouter);

const corsOriginValidator: cors.CorsOptions["origin"] = (origin, callback) => {
  // Server-to-server requests (webhooks, curl, supertest) have no Origin header
  if (!origin) return callback(null, true);
  if (config.allowedOrigins.includes(origin)) return callback(null, true);
  if (!config.isProduction && /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/i.test(origin)) {
    return callback(null, true);
  }
  return callback(null, false);
};

app.use(cors({ origin: corsOriginValidator, methods: ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"] }));
app.use(express.json({ limit: "256kb" }));
app.use(express.urlencoded({ extended: true, limit: "256kb" }));
app.use(express.text({ type: ["text/csv", "text/plain"], limit: "2mb" }));

const isTestEnv = config.nodeEnv === "test";
const leadsRateLimiter = rateLimit({
  windowMs: 60 * 1000,
  max: 120,
  standardHeaders: true,
  legacyHeaders: false,
  skip: (req) => isTestEnv && !req.header("x-enforce-rate-limit"),
});
const webhooksRateLimiter = rateLimit({
  windowMs: 60 * 1000,
  max: 600,
  standardHeaders: true,
  legacyHeaders: false,
  skip: (req) => isTestEnv && !req.header("x-enforce-rate-limit"),
});

// Mount Routes
app.use("/health", healthRouter);
app.use("/webhooks/vobiz", webhooksRateLimiter, vobizRouter);
app.use("/webhooks", webhooksRateLimiter, webhooksRouter);
app.use("/leads", leadsRateLimiter, leadsRouter);
app.use("/calls", callsRouter);
app.use("/internal", internalRouter);
app.use("/dnc", dncRouter);
app.use("/crm/v1", crmRouter);

// R10: Add GET /callbacks (list, filter by status and date) behind the existing internal token
app.get("/callbacks", requireInternalToken, async (req: Request, res: Response, next) => {
  try {
    const validated = ListCallbacksQuerySchema.parse(req.query);
    const callbacks = await listCallbacks({
      status: validated.status,
      date: validated.date,
    });
    res.status(200).json({
      success: true,
      callbacks,
      count: callbacks.length,
    });
  } catch (err) {
    next(err);
  }
});

app.get("/", (_req: Request, res: Response) => {
  res.json({
    message: "Telugu Voice Agent API - Phase 1",
    documentation: {
      health: "GET /health",
      webhooks: "POST /webhooks/leads",
      leads: "POST /leads/upload",
      calls: ["GET /calls", "GET /calls/:id"],
      internal: ["POST /internal/calls/:id/events", "POST /internal/calls/:id/outcome"],
      dnc: ["POST /dnc", "GET /dnc"],
    },
  });
});

// 404 Handler
app.use((_req: Request, res: Response) => {
  res.status(404).json({
    error: "NOT_FOUND",
    message: "Requested endpoint does not exist",
  });
});

// Global Error Handler
app.use(errorHandler);

export default app;
