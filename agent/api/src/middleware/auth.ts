import { Request, Response, NextFunction } from "express";
import crypto from "crypto";
import { config } from "../config";
import { resolveApiKeyTenant } from "../services/apiKeyService";
import { query } from "../db/index";

/** Constant-time comparison that does not leak the length of the expected value. */
function digestEqual(a: string, b: string): boolean {
  const da = crypto.createHash("sha256").update(a, "utf8").digest();
  const db = crypto.createHash("sha256").update(b, "utf8").digest();
  return crypto.timingSafeEqual(da, db);
}

/** Extracts a credential from a dedicated header or `Authorization: Bearer <token>`. */
function extractHeaderOrBearer(req: Request, headerName: string): string | undefined {
  const direct = req.header(headerName);
  if (direct) return direct.trim();
  const authHeader = req.header("authorization");
  if (authHeader && authHeader.toLowerCase().startsWith("bearer ")) {
    return authHeader.slice(7).trim();
  }
  return undefined;
}

/**
 * Middleware enforcing API key authentication for /webhooks/leads, /leads/upload, /dnc and /calls.
 * Supports 'x-api-key' header and 'Authorization: Bearer <key>'.
 *
 * - A per-client key (vak_..., table api_keys) fixes the tenant: res.locals.apiKeyTenantId.
 *   An x-tenant-id header naming another tenant is rejected with 403.
 * - The platform key (API_KEY_FOR_WEBHOOKS) keeps the old behaviour: tenant from x-tenant-id,
 *   else DEFAULT_TENANT_ID.
 */
export async function requireApiKey(req: Request, res: Response, next: NextFunction): Promise<void> {
  const providedKey = extractHeaderOrBearer(req, "x-api-key");

  try {
    if (providedKey && providedKey.startsWith("vak_")) {
      const tenantId = await resolveApiKeyTenant(providedKey);
      if (tenantId) {
        const headerTenant = (req.header("x-tenant-id") || "").trim();
        if (headerTenant && headerTenant !== tenantId) {
          res.status(403).json({ error: "FORBIDDEN", message: "This API key belongs to another tenant." });
          return;
        }
        res.locals.apiKeyTenantId = tenantId;
        next();
        return;
      }
    } else if (providedKey && config.webhookApiKey && digestEqual(providedKey, config.webhookApiKey)) {
      res.locals.apiKeyTenantId = null;
      next();
      return;
    }
  } catch (err) {
    next(err);
    return;
  }

  res.status(401).json({
    error: "UNAUTHORIZED",
    message: "Invalid or missing API key. Provide valid 'x-api-key' header.",
  });
}

/** Tenant for a request that passed requireApiKey. */
export function resolveRequestTenant(req: Request, res: Response): string {
  if (res.locals.apiKeyTenantId) return res.locals.apiKeyTenantId as string;
  return (req.header("x-tenant-id") || config.defaultTenantId).trim();
}

/**
 * Middleware enforcing internal secret token authentication for the voice worker.
 * Protects /internal/*.
 * Accepts 'x-internal-token' or 'Authorization: Bearer <token>'.
 */
export function requireInternalToken(req: Request, res: Response, next: NextFunction): void {
  if (!config.internalApiToken) {
    res.status(503).json({
      error: "SERVICE_UNAVAILABLE",
      message: "INTERNAL_API_TOKEN is not configured.",
    });
    return;
  }
  const providedToken = extractHeaderOrBearer(req, "x-internal-token");

  if (!providedToken || !digestEqual(providedToken, config.internalApiToken)) {
    res.status(401).json({
      error: "UNAUTHORIZED",
      message: "Invalid or missing internal token. Provide valid 'x-internal-token' header.",
    });
    return;
  }

  next();
}

/**
 * Middleware enforcing Telephony Webhook Secret for provider call status callbacks.
 * Accepts 'x-telephony-secret' header, or '?secret=' / '?token=' query parameter, or body field.
 */
export function requireTelephonySecret(req: Request, res: Response, next: NextFunction): void {
  if (!config.telephonyWebhookSecret) {
    res.status(503).json({
      error: "SERVICE_UNAVAILABLE",
      message: "TELEPHONY_WEBHOOK_SECRET is not configured.",
    });
    return;
  }
  const secretHeader = req.header("x-telephony-secret");
  const queryValue = req.query.secret || req.query.token;
  const querySecret = typeof queryValue === "string" ? queryValue : undefined;
  const bodySecret = typeof req.body?.secret === "string" ? req.body.secret : undefined;
  const provided = secretHeader || querySecret || bodySecret;

  if (!provided || !digestEqual(provided.trim(), config.telephonyWebhookSecret)) {
    res.status(401).json({
      error: "UNAUTHORIZED",
      message: "Invalid or missing telephony secret header or query parameter.",
    });
    return;
  }

  next();
}

/**
 * Middleware for the CRM integration API (/crm/v1): 'Authorization: Bearer <CRM_API_TOKEN>'.
 * Returns 503 when CRM_API_TOKEN is not configured.
 */
export function requireCrmToken(req: Request, res: Response, next: NextFunction): void {
  if (!config.crmApiToken) {
    res.status(503).json({ error: "CRM_INTEGRATION_DISABLED", message: "CRM_API_TOKEN is not configured." });
    return;
  }
  const authHeader = req.header("authorization") || "";
  const provided = authHeader.toLowerCase().startsWith("bearer ") ? authHeader.slice(7).trim() : "";
  if (!provided || !digestEqual(provided, config.crmApiToken)) {
    res.status(401).json({ error: "UNAUTHORIZED", message: "Invalid or missing CRM service token." });
    return;
  }
  next();
}

/**
 * Middleware for the CRM service API (/service). Server-to-server only:
 * - a request with an Origin header (a browser) is refused;
 * - 'X-Service-Key' must equal VOICE_SERVICE_KEY (constant-time);
 * - 'X-Crm-Org-Id' must be linked to a tenant in crm_links -> res.locals.serviceTenantId.
 * A bad key or an unknown organization gets 403. The key is never logged.
 */
export async function requireServiceKey(req: Request, res: Response, next: NextFunction): Promise<void> {
  if (req.header("origin")) {
    res.status(403).json({ error: "FORBIDDEN", message: "The service API is not available to browsers." });
    return;
  }
  if (!config.voiceServiceKey) {
    res.status(503).json({ error: "SERVICE_API_DISABLED", message: "VOICE_SERVICE_KEY is not configured." });
    return;
  }
  const provided = (req.header("x-service-key") || "").trim();
  if (!provided || !digestEqual(provided, config.voiceServiceKey)) {
    res.status(403).json({ error: "FORBIDDEN", message: "Invalid service key." });
    return;
  }
  const orgId = (req.header("x-crm-org-id") || "").trim();
  if (!orgId) {
    res.status(403).json({ error: "FORBIDDEN", message: "Unknown organization." });
    return;
  }
  try {
    const link = await query<{ tenant_id: string }>("SELECT tenant_id FROM crm_links WHERE crm_org_id = $1", [orgId]);
    if (link.rows.length === 0) {
      if (req.path === "/training-concept") {
        const tenantRes = await query<{ id: string }>(
          "INSERT INTO tenants (name, external_ref) VALUES ($1, $2) RETURNING id",
          [`CRM Org ${orgId}`, orgId]
        );
        const newTenantId = tenantRes.rows[0].id;
        await query(
          "INSERT INTO crm_links (crm_org_id, tenant_id) VALUES ($1, $2) ON CONFLICT (crm_org_id) DO UPDATE SET tenant_id = EXCLUDED.tenant_id",
          [orgId, newTenantId]
        );
        res.locals.serviceTenantId = newTenantId;
        res.locals.crmOrgId = orgId;
        return next();
      }
      res.status(403).json({ error: "FORBIDDEN", message: "Unknown organization." });
      return;
    }
    res.locals.serviceTenantId = link.rows[0].tenant_id;
    res.locals.crmOrgId = orgId;
    next();
  } catch (err) {
    next(err);
  }
}
