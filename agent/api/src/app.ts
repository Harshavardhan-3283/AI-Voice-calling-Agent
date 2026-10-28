import express, { Request, Response } from "express";
import cors from "cors";
import healthRouter from "./routes/health";
import webhooksRouter from "./routes/webhooks";
import leadsRouter from "./routes/leads";
import callsRouter from "./routes/calls";
import internalRouter from "./routes/internal";
import dncRouter from "./routes/dnc";
import crmRouter from "./routes/crm";
import twilioRouter from "./routes/twilio";
import vobizRouter from "./routes/vobiz";
import serviceRouter from "./routes/service";
import { errorHandler } from "./middleware/errorHandler";
import { requireInternalToken } from "./middleware/auth";
import { listCallbacks } from "./services/callService";
import { ListCallbacksQuerySchema } from "./schemas/index";

export const app = express();

// CRM service API: server-to-server only, mounted before CORS so browsers never get CORS headers for it.
app.use("/service", express.json(), serviceRouter);

app.use(cors());
app.use(express.json());
app.use(express.urlencoded({ extended: true }));
app.use(express.text({ type: ["text/csv", "text/plain"] }));

// Mount Routes
app.use("/health", healthRouter);
app.use("/webhooks/twilio", twilioRouter);
app.use("/webhooks/vobiz", vobizRouter);
app.use("/webhooks", webhooksRouter);
app.use("/leads", leadsRouter);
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
