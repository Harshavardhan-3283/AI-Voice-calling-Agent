import { config } from "../config";
import { query } from "../db/index";
import { isNumberDnc } from "../services/dncService";
import { checkCallingWindow } from "../utils/callingWindow";
import { normalizeIndianPhone } from "../utils/phone";

export type DialGateAction = "allow" | "block" | "reschedule" | "exhaust" | "retry_10s";

export interface DialGateResult {
  allowed: boolean;
  action: DialGateAction;
  reason: string;
  details?: Record<string, any>;
}

export interface DialGateLead {
  id: string;
  tenant_id: string;
  name: string;
  phone_e164: string;
  attempts: number;
  status: string;
}

/**
 * Evaluates all compliance and operational checks in strict priority order before dialing.
 */
export async function evaluateDialGate(
  tenantId: string,
  lead: DialGateLead,
  overrideNow?: Date,
  options?: { hasTrainingConcept?: boolean; crmProjectId?: string | null }
): Promise<DialGateResult> {
  // Check 1: Dev allowlist (Non-production environments must never call numbers outside allowlist)
  if (!config.isProduction) {
    const phone = normalizeIndianPhone(lead.phone_e164) || lead.phone_e164;
    const isAllowlisted = config.dialAllowlist.includes(phone);
    if (!isAllowlisted) {
      return {
        allowed: false,
        action: "block",
        reason: "DEV_ALLOWLIST_RESTRICTED",
        details: {
          phone: lead.phone_e164,
          environment: config.nodeEnv,
          message: "Number is not on DIAL_ALLOWLIST in non-production environment.",
        },
      };
    }
  }

  // Check 2: DNC Registry Check (Re-checked at dial time)
  const isDnc = await isNumberDnc(tenantId, lead.phone_e164);
  if (isDnc) {
    return {
      allowed: false,
      action: "block",
      reason: "DNC_REGISTERED_AT_DIAL_TIME",
      details: {
        phone: lead.phone_e164,
        message: "Phone number is on the Do Not Call registry.",
      },
    };
  }

  // Check 3: Calling Hours Window (09:00 - 21:00 Asia/Kolkata); off with ENFORCE_CALLING_HOURS=false
  const windowCheck = checkCallingWindow(
    overrideNow || new Date(),
    config.callWindowStart,
    config.callWindowEnd
  );
  if (!windowCheck.isInside) {
    return {
      allowed: false,
      action: "reschedule",
      reason: "OUTSIDE_CALLING_HOURS_WINDOW",
      details: {
        currentKolkataTime: windowCheck.currentKolkataTime,
        windowStart: windowCheck.windowStart,
        windowEnd: windowCheck.windowEnd,
        nextWindowStart: windowCheck.nextWindowStart.toISOString(),
        delayMs: windowCheck.delayMsUntilNextWindow,
      },
    };
  }

  // Check 4: Maximum Attempts Cap (< 3)
  if (lead.attempts >= 3) {
    return {
      allowed: false,
      action: "exhaust",
      reason: "MAX_ATTEMPTS_EXHAUSTED",
      details: {
        attempts: lead.attempts,
        maxAttempts: 3,
        message: "Maximum attempt limit (3) reached for this lead.",
      },
    };
  }

  // Check 5: Active Business Profile (R6.7.1: organization or project must have an active profile version or training facts).
  // A call that already carries this project's Training Room concept does not need the shared profile row.
  if (!options?.hasTrainingConcept) {
    const crmProjectId = (options?.crmProjectId || "").trim() || null;
    if (crmProjectId) {
      const ptpRes = await query<{ id: string }>(
        `SELECT id FROM project_training_profiles WHERE tenant_id = $1 AND crm_project_id = $2 LIMIT 1`,
        [tenantId, crmProjectId]
      );
      if (ptpRes.rows.length === 0) {
        const ppRes = await query<{ id: string }>(
          `SELECT pp.id
           FROM tenants t
           JOIN profile_projects pp ON pp.version_id = t.active_profile_version_id
           WHERE t.id = $1 AND pp.crm_project_id = $2
           LIMIT 1`,
          [tenantId, crmProjectId]
        );
        if (ppRes.rows.length === 0) {
          return {
            allowed: false,
            action: "block",
            reason: "no_business_profile",
            details: {
              message: "Project has no active Training Room profile.",
            },
          };
        }
      }
    } else {
      const tenantRes = await query<{ active_profile_version_id: string | null }>(
        `SELECT active_profile_version_id FROM tenants WHERE id = $1`,
        [tenantId]
      );
      if (!tenantRes.rows[0]?.active_profile_version_id) {
        const agentFacts = await query<{ project_facts: string | null }>(
          `SELECT project_facts FROM agents WHERE tenant_id = $1 AND LENGTH(TRIM(project_facts)) > 0 LIMIT 1`,
          [tenantId]
        );
        if (!agentFacts.rows[0]?.project_facts) {
          return {
            allowed: false,
            action: "block",
            reason: "no_business_profile",
            details: {
              message: "Organization has no active business profile.",
            },
          };
        }
      }
    }
  }

  // Check 6: Active Calls Concurrency Limit ('queued', 'ringing', 'answered', and 'unknown' = request timed out, may be live)
  const activeRes = await query<{ count: string }>(
    `
    SELECT COUNT(*) AS count
    FROM calls
    WHERE tenant_id = $1
      AND status IN ('queued', 'ringing', 'answered', 'unknown')
    `,
    [tenantId]
  );
  const activeCount = parseInt(activeRes.rows[0]?.count || "0", 10);

  if (activeCount >= config.maxConcurrentCalls) {
    return {
      allowed: false,
      action: "retry_10s",
      reason: "CONCURRENCY_LIMIT_REACHED",
      details: {
        activeCalls: activeCount,
        maxConcurrentCalls: config.maxConcurrentCalls,
      },
    };
  }

  return {
    allowed: true,
    action: "allow",
    reason: "ALL_GATES_PASSED",
    details: {
      phone: lead.phone_e164,
      attempts: lead.attempts,
      activeCalls: activeCount,
    },
  };
}
