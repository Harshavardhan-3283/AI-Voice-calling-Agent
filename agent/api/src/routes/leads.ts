import { Router, Request, Response, NextFunction } from "express";
import { processCsvLeads } from "../services/leadService";
import { AppError } from "../middleware/errorHandler";
import { requireApiKey, resolveRequestTenant } from "../middleware/auth";

const router = Router();

/**
 * POST /leads/upload
 * Bulk lead upload via CSV (name, phone, project, consent_source).
 * Protected with x-api-key header.
 * Supports raw text/csv bodies or JSON { csv: "..." }.
 */
router.post(
  "/upload",
  requireApiKey,
  async (req: Request, res: Response, next: NextFunction) => {
    try {
      const tenantId = resolveRequestTenant(req, res);

      let csvContent = "";
      if (typeof req.body === "string") {
        csvContent = req.body;
      } else if (req.body && typeof req.body.csv === "string") {
        csvContent = req.body.csv;
      } else if (Buffer.isBuffer(req.body)) {
        csvContent = req.body.toString("utf-8");
      } else {
        throw new AppError(
          "Invalid CSV payload. Provide raw CSV text or a JSON object with a 'csv' string field.",
          400,
          "INVALID_PAYLOAD"
        );
      }

      if (!csvContent.trim()) {
        throw new AppError("Empty CSV content provided", 400, "EMPTY_CSV");
      }

      const summary = await processCsvLeads(tenantId, csvContent);

      res.status(200).json({
        success: true,
        message: `Processed ${summary.total} records: ${summary.created} created, ${summary.skipped} skipped.`,
        summary,
      });
    } catch (err) {
      next(err);
    }
  }
);

export default router;
