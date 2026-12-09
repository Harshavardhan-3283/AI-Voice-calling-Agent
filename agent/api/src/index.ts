import app from "./app";
import { config } from "./config";
import { startRecordingRetention } from "./services/callRecordService";
import { deliverPendingCrmEvents } from "./services/crmOutboxService";

const port = config.port;

process.on("exit", (code) => {
  console.log(`[API] Process exiting with code: ${code}`);
});
process.on("SIGTERM", () => {
  console.log(`[API] Received SIGTERM`);
  process.exit(0);
});
process.on("SIGINT", () => {
  console.log(`[API] Received SIGINT`);
  process.exit(0);
});
process.on("SIGHUP", () => {
  console.log(`[API] Received SIGHUP (ignored)`);
});

const server = app.listen(port, () => {
  console.log(`[API] Telugu Voice Agent API server listening on http://localhost:${port}`);
  console.log(`[API] Health check available at http://localhost:${port}/health`);
  // Deletes recordings older than RECORDING_RETENTION_DAYS now and every 24 hours.
  startRecordingRetention();
  // Retry any pending CRM webhook events (including call.completed -> WhatsApp follow-ups) every 15s.
  const outboxTimer = setInterval(() => {
    deliverPendingCrmEvents().catch(() => {});
  }, 15_000);
  if (typeof outboxTimer.unref === "function") outboxTimer.unref();
});

export default server;
