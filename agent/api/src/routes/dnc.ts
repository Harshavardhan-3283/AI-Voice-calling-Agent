import { Router, Request, Response, NextFunction } from "express";
import { AddDncSchema } from "../schemas/index";
import { addDncNumber, listDncNumbers } from "../services/dncService";
import { requireApiKey, resolveRequestTenant } from "../middleware/auth";

const router = Router();

// Protect all DNC endpoints with API key
router.use(requireApiKey);

/**
 * POST /dnc
 * Adds a phone number to the tenant's Do Not Call (DNC) registry.
 */
router.post("/", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const tenantId = resolveRequestTenant(req, res);
    const validated = AddDncSchema.parse(req.body);

    const record = await addDncNumber(tenantId, validated.phone, validated.reason);

    res.status(201).json({
      success: true,
      message: `Phone number ${record.phone_e164} added to DNC registry.`,
      dnc: record,
    });
  } catch (err) {
    next(err);
  }
});

/**
 * GET /dnc
 * Lists all DNC numbers registered for the tenant.
 */
router.get("/", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const tenantId = resolveRequestTenant(req, res);
    const numbers = await listDncNumbers(tenantId);

    res.json({
      success: true,
      count: numbers.length,
      dnc_numbers: numbers,
    });
  } catch (err) {
    next(err);
  }
});

export default router;
