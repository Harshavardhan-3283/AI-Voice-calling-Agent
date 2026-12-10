import { Router, Request, Response, NextFunction } from "express";
import { listCalls, getCallById } from "../services/callService";
import { requireApiKey, resolveRequestTenant } from "../middleware/auth";
import { paramString } from "../utils/http";

const router = Router();

// Call records include phone numbers and transcripts: API key required (tenant from the key).
router.use(requireApiKey);

/**
 * GET /calls
 * Lists calls for the tenant with optional pagination and filters.
 */
router.get("/", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const tenantId = resolveRequestTenant(req, res);
    const page = parseInt(req.query.page as string, 10) || 1;
    const limit = parseInt(req.query.limit as string, 10) || 20;
    const status = req.query.status as string | undefined;
    const outcome = req.query.outcome as string | undefined;

    const result = await listCalls({
      tenantId,
      page,
      limit,
      status,
      outcome,
    });

    res.json({
      success: true,
      ...result,
    });
  } catch (err) {
    next(err);
  }
});

/**
 * GET /calls/:id
 * Retrieves detailed call record including lead, agent, and turn events.
 */
router.get("/:id", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const tenantId = resolveRequestTenant(req, res);
    const id = paramString(req);
    const call = await getCallById(tenantId, id);

    res.json({
      success: true,
      call,
    });
  } catch (err) {
    next(err);
  }
});

export default router;
