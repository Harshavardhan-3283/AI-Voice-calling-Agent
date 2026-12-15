import { readVobizConfig } from "../telephony/vobiz_stream.provider";
import { query } from "../db/index";
import { upsertPhoneNumber } from "./phoneNumberService";
import { last4, normalizeE164 } from "../utils/phone";

export class VobizApiError extends Error {
  public readonly httpStatus: number;
  public readonly code: string;

  constructor(httpStatus: number, code: string, message: string) {
    super(message);
    this.name = "VobizApiError";
    this.httpStatus = httpStatus;
    this.code = code;
  }
}

export interface VobizInventoryNumber {
  id: string;
  e164: string;
  country: string;
  region: string;
  status: string;
  setup_fee: number | string | null;
  monthly_fee: number | string | null;
  currency: string;
  voice_enabled: boolean;
}

export interface VobizOwnedNumber {
  id: string;
  e164: string;
  country: string;
  region: string;
  status: string;
  voice_enabled: boolean;
  application_id: string | null;
}

function readVobizNumberConfig(env: NodeJS.ProcessEnv = process.env) {
  const base = readVobizConfig(env);
  return {
    ...base,
    applicationId: (env.VOBIZ_APPLICATION_ID || "").trim(),
    trunkGroupId: (env.VOBIZ_TRUNK_GROUP_ID || "").trim(),
  };
}

function requireValidE164(raw: string): string {
  const normalized = normalizeE164(raw);
  if (!normalized || !/^\+\d{7,15}$/.test(normalized)) {
    throw new VobizApiError(400, "INVALID_PHONE", "Phone number must be a valid E.164 number (e.g. +918064273375).");
  }
  return normalized;
}

function extractVobizErrorMessage(body: any): string {
  const e = body?.error;
  if (typeof e === "string") return e;
  return [e?.code, e?.message, body?.message, body?.detail].filter(Boolean).join(" ").trim();
}

function mapVobizHttpError(status: number, body: any): VobizApiError {
  const detail = extractVobizErrorMessage(body);
  if (/paid_balance_required/i.test(detail)) {
    return new VobizApiError(
      402,
      "VOBIZ_PAID_BALANCE_REQUIRED",
      "Vobiz requires paid wallet funds before purchasing new numbers (trial credits cannot buy numbers). Add funds in your Vobiz dashboard, or switch to the 'Use Already-Owned Number' tab to assign a number you already own."
    );
  }
  if (/already[_\s-]?owned/i.test(detail)) {
    return new VobizApiError(
      409,
      "VOBIZ_ALREADY_OWNED",
      "That number is already owned in Vobiz. Pick a different number from inventory, or assign it from the 'Use Already-Owned Number' tab."
    );
  }
  if (status === 401) {
    return new VobizApiError(502, "VOBIZ_AUTH_FAILED", "Vobiz authentication failed. Check VOBIZ_AUTH_ID and VOBIZ_AUTH_TOKEN.");
  }
  if (status === 402) {
    return new VobizApiError(402, "VOBIZ_INSUFFICIENT_BALANCE", detail || "Insufficient funds in your Vobiz wallet. Add funds in Vobiz before buying a number.");
  }
  if (status === 403) {
    return new VobizApiError(403, "VOBIZ_FORBIDDEN", detail || "Vobiz denied the request. Verify Vobiz KYC approval and paid account status.");
  }
  if (status === 404) {
    return new VobizApiError(404, "VOBIZ_NOT_FOUND", detail || "Requested Vobiz number or resource was not found.");
  }
  if (status === 409) {
    return new VobizApiError(409, "VOBIZ_CONFLICT", detail || "Number is no longer available in Vobiz inventory.");
  }
  if (status >= 400 && status < 500) {
    return new VobizApiError(400, "VOBIZ_BAD_REQUEST", detail || `Vobiz rejected request (${status}).`);
  }
  return new VobizApiError(502, "VOBIZ_UPSTREAM_ERROR", detail || `Vobiz returned ${status}.`);
}

async function vobizFetchJson<T = any>(
  path: string,
  options: { method?: string; body?: Record<string, unknown>; accountSegment?: "Account" | "account" } = {},
  env: NodeJS.ProcessEnv = process.env
): Promise<T> {
  const cfg = readVobizNumberConfig(env);
  if (!cfg.authId || !cfg.authToken) {
    throw new VobizApiError(
      503,
      "VOBIZ_NOT_CONFIGURED",
      "Vobiz credentials are not configured on the voice server (VOBIZ_AUTH_ID / VOBIZ_AUTH_TOKEN)."
    );
  }

  const controller = new AbortController();
  const timeoutMs = Number.isFinite(cfg.timeoutMs) && cfg.timeoutMs > 0 ? cfg.timeoutMs : 10000;
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const headers: Record<string, string> = {
      "X-Auth-ID": cfg.authId,
      "X-Auth-Token": cfg.authToken,
      Accept: "application/json",
    };
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
    }

    const segment = options.accountSegment || "Account";
    const res = await fetch(`${cfg.apiBase}/api/v1/${segment}/${encodeURIComponent(cfg.authId)}${path}`, {
      method: options.method || "GET",
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      signal: controller.signal,
    });

    const rawText = await res.text();
    let parsed: any = {};
    if (rawText) {
      try {
        parsed = JSON.parse(rawText);
      } catch {
        parsed = { message: rawText.slice(0, 300) };
      }
    }

    if (!res.ok) {
      throw mapVobizHttpError(res.status, parsed);
    }
    return parsed as T;
  } catch (err: any) {
    if (err instanceof VobizApiError) throw err;
    if (err?.name === "AbortError") {
      throw new VobizApiError(504, "VOBIZ_TIMEOUT", "Timed out waiting for Vobiz API response.");
    }
    throw new VobizApiError(502, "VOBIZ_UNREACHABLE", `Could not reach Vobiz API: ${err?.message || "network error"}`);
  } finally {
    clearTimeout(timer);
  }
}

function normalizeE164Field(raw: any): string {
  const s = String(raw || "").trim();
  if (!s) return "";
  return s.startsWith("+") ? s : `+${s.replace(/[^\d]/g, "")}`;
}

export async function getVobizBalance(currency = "INR", env: NodeJS.ProcessEnv = process.env): Promise<{ balance: number | string | null; currency: string } | null> {
  try {
    const data = await vobizFetchJson<any>(`/balance/${encodeURIComponent(currency.toUpperCase())}`, {}, env);
    const bal = data?.balance ?? data?.amount ?? data?.cash_credits ?? data?.data?.balance ?? null;
    return { balance: bal, currency: (data?.currency || currency).toUpperCase() };
  } catch {
    return null;
  }
}

export async function listVobizInventory(
  params: { country?: string; search?: string; page?: number; perPage?: number; currency?: string } = {},
  env: NodeJS.ProcessEnv = process.env
) {
  const country = (params.country || "IN").trim().toUpperCase();
  const search = (params.search || "").trim().toLowerCase();
  const page = Math.max(1, Number(params.page) || 1);
  const perPage = Math.min(100, Math.max(1, Number(params.perPage) || 25));

  const qs = new URLSearchParams();
  if (country) qs.set("country", country);
  qs.set("page", String(page));
  qs.set("per_page", String(perPage));
  if (search) qs.set("search", search);

  const data = await vobizFetchJson<any>(`/inventory/numbers?${qs.toString()}`, {}, env);
  const rawItems: any[] = Array.isArray(data?.items)
    ? data.items
    : Array.isArray(data?.numbers)
    ? data.numbers
    : Array.isArray(data?.objects)
    ? data.objects
    : [];

  let items: VobizInventoryNumber[] = rawItems.map((it) => ({
    id: String(it.id ?? it.e164 ?? it.number ?? ""),
    e164: normalizeE164Field(it.e164 ?? it.number ?? it.id),
    country: String(it.country || country || "IN"),
    region: String(it.region || it.city || it.area || ""),
    status: String(it.status || "available"),
    setup_fee: it.setup_fee ?? it.setup_rate ?? null,
    monthly_fee: it.monthly_fee ?? it.monthly_rental_rate ?? null,
    currency: String(it.currency || "INR"),
    voice_enabled: it.voice_enabled !== undefined ? Boolean(it.voice_enabled) : true,
  }));

  if (search) {
    items = items.filter(
      (it) =>
        it.e164.toLowerCase().includes(search) ||
        it.region.toLowerCase().includes(search) ||
        it.country.toLowerCase().includes(search)
    );
  }

  const balance = await getVobizBalance(params.currency || "INR", env);
  return {
    items,
    page: Number(data?.page || page),
    per_page: Number(data?.per_page || perPage),
    total: search ? items.length : Number(data?.total ?? items.length),
    balance,
  };
}

export async function listVobizOwnedNumbers(
  params: { search?: string; page?: number; perPage?: number } = {},
  env: NodeJS.ProcessEnv = process.env
) {
  const search = (params.search || "").trim().toLowerCase();
  const page = Math.max(1, Number(params.page) || 1);
  const perPage = Math.min(100, Math.max(1, Number(params.perPage) || 50));

  const qs = new URLSearchParams();
  qs.set("page", String(page));
  qs.set("per_page", String(perPage));
  if (search) qs.set("search", search);

  const data = await vobizFetchJson<any>(`/numbers?${qs.toString()}`, {}, env);
  const rawItems: any[] = Array.isArray(data?.items)
    ? data.items
    : Array.isArray(data?.numbers)
    ? data.numbers
    : Array.isArray(data?.objects)
    ? data.objects
    : [];

  let items: VobizOwnedNumber[] = rawItems.map((it) => ({
    id: String(it.id ?? it.e164 ?? it.number ?? ""),
    e164: normalizeE164Field(it.e164 ?? it.number),
    country: String(it.country || ""),
    region: String(it.region || it.city || ""),
    status: String(it.status || "active"),
    voice_enabled: it.voice_enabled !== undefined ? Boolean(it.voice_enabled) : true,
    application_id: it.application_id || it.app_id || null,
  }));

  if (search) {
    items = items.filter(
      (it) => it.e164.toLowerCase().includes(search) || it.region.toLowerCase().includes(search)
    );
  }

  return {
    items,
    page: Number(data?.page || page),
    per_page: Number(data?.per_page || perPage),
    total: search ? items.length : Number(data?.total ?? items.length),
  };
}

export async function assignVobizNumberToTrunk(
  params: { e164: string; trunkGroupId?: string },
  env: NodeJS.ProcessEnv = process.env
) {
  const normalized = requireValidE164(params.e164);
  const cfg = readVobizNumberConfig(env);
  const trunkGroupId = (params.trunkGroupId || cfg.trunkGroupId || "").trim();
  if (!trunkGroupId) {
    throw new VobizApiError(400, "MISSING_TRUNK_GROUP_ID", "trunk_group_id (or VOBIZ_TRUNK_GROUP_ID) is required to assign a SIP trunk.");
  }
  const data = await vobizFetchJson<any>(
    `/numbers/${encodeURIComponent(normalized)}/assign`,
    { method: "POST", body: { trunk_group_id: trunkGroupId } },
    env
  );
  return { e164: normalized, trunk_group_id: trunkGroupId, status: String(data?.status || "assigned") };
}

export async function assignVobizNumberToSubaccount(
  params: { e164: string; subAccountId: string },
  env: NodeJS.ProcessEnv = process.env
) {
  const normalized = requireValidE164(params.e164);
  const subAccountId = (params.subAccountId || "").trim();
  if (!subAccountId) {
    throw new VobizApiError(400, "MISSING_SUB_ACCOUNT_ID", "sub_account_id is required to assign a sub-account.");
  }
  const data = await vobizFetchJson<any>(
    `/numbers/${encodeURIComponent(normalized)}/assign-subaccount`,
    { method: "POST", body: { sub_account_id: subAccountId }, accountSegment: "account" },
    env
  );
  return { e164: normalized, sub_account_id: subAccountId, status: String(data?.status || "assigned") };
}

export async function releaseVobizNumber(
  params: { e164: string; tenantId?: string },
  env: NodeJS.ProcessEnv = process.env
) {
  const normalized = requireValidE164(params.e164);
  await vobizFetchJson<any>(
    `/numbers/${encodeURIComponent(normalized)}`,
    { method: "DELETE" },
    env
  );
  if (params.tenantId) {
    await query(`DELETE FROM phone_numbers WHERE tenant_id = $1 AND e164 = $2`, [
      params.tenantId,
      normalized,
    ]);
  }
  console.info(`[VobizRelease] Released e164=...${last4(normalized)} tenant=${params.tenantId || "any"}`);
  return { e164: normalized, released: true };
}

export async function purchaseVobizNumber(
  params: {
    e164: string;
    currency?: string;
    tenantId: string;
    label?: string;
    attachApplication?: boolean;
    trunkGroupId?: string;
    subAccountId?: string;
  },
  env: NodeJS.ProcessEnv = process.env
) {
  const normalized = requireValidE164(params.e164);

  const currency = (params.currency || "INR").trim().toUpperCase();
  const purchaseRes = await vobizFetchJson<any>(
    "/numbers/purchase-from-inventory",
    { method: "POST", body: { e164: normalized, currency } },
    env
  );

  const cfg = readVobizNumberConfig(env);
  let applicationAttached = false;
  let applicationWarning: string | null = null;
  if (params.attachApplication !== false && cfg.applicationId) {
    try {
      await vobizFetchJson(
        `/numbers/${encodeURIComponent(normalized)}/application`,
        { method: "POST", body: { application_id: cfg.applicationId } },
        env
      );
      applicationAttached = true;
    } catch (err: any) {
      applicationWarning = `Number purchased, but attaching VOBIZ_APPLICATION_ID failed: ${err?.message || "unknown error"}`;
      console.warn(`[VobizPurchase] e164=...${last4(normalized)} attach warning: ${applicationWarning}`);
    }
  }

  let trunkAssigned = false;
  let trunkWarning: string | null = null;
  const effectiveTrunkId = (params.trunkGroupId || cfg.trunkGroupId || "").trim();
  if (effectiveTrunkId) {
    try {
      await assignVobizNumberToTrunk({ e164: normalized, trunkGroupId: effectiveTrunkId }, env);
      trunkAssigned = true;
    } catch (err: any) {
      trunkWarning = `Number purchased, but SIP trunk assign failed: ${err?.message || "unknown error"}`;
      console.warn(`[VobizPurchase] e164=...${last4(normalized)} trunk warning: ${trunkWarning}`);
    }
  }

  let subaccountAssigned = false;
  let subaccountWarning: string | null = null;
  if ((params.subAccountId || "").trim()) {
    try {
      await assignVobizNumberToSubaccount(
        { e164: normalized, subAccountId: params.subAccountId!.trim() },
        env
      );
      subaccountAssigned = true;
    } catch (err: any) {
      subaccountWarning = `Number purchased, but sub-account assign failed: ${err?.message || "unknown error"}`;
      console.warn(`[VobizPurchase] e164=...${last4(normalized)} subaccount warning: ${subaccountWarning}`);
    }
  }

  await upsertPhoneNumber({
    e164: normalized,
    tenantId: params.tenantId,
    label: params.label || "CRM Project",
    inboundEnabled: true,
    outboundEnabled: true,
  });

  console.info(
    `[VobizPurchase] Purchased e164=...${last4(normalized)} tenant=${params.tenantId} appAttached=${applicationAttached} trunkAssigned=${trunkAssigned}`
  );

  return {
    e164: normalized,
    status: String(purchaseRes?.status || "purchased"),
    application_attached: applicationAttached,
    application_warning: applicationWarning,
    trunk_assigned: trunkAssigned,
    trunk_warning: trunkWarning,
    subaccount_assigned: subaccountAssigned,
    subaccount_warning: subaccountWarning,
    activation_note: "Number purchased from Vobiz. New numbers typically take ~2 minutes to activate for calls.",
  };
}
