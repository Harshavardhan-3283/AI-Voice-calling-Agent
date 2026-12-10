import { z } from "zod";
import { CALL_STATUSES } from "../types/call";

/**
 * Webhook lead payload schema
 */
export const WebhookLeadSchema = z.object({
  name: z.string().min(1, "Name is required"),
  phone: z.string().min(1, "Phone is required"),
  project: z.string().optional(),
  source: z.string().optional().default("webhook"),
  consent_text: z.string().optional(),
});

export type WebhookLeadInput = z.infer<typeof WebhookLeadSchema>;

/**
 * DNC add payload schema
 */
export const AddDncSchema = z.object({
  phone: z.string().min(1, "Phone is required"),
  reason: z.string().optional().default("Customer requested Do Not Call"),
});

export type AddDncInput = z.infer<typeof AddDncSchema>;

/**
 * Internal call event payload schema
 */
export const CallEventSchema = z.object({
  type: z.string().min(1, "Event type is required"),
  payload: z.record(z.string(), z.any()).optional().default({}),
});

export type CallEventInput = z.infer<typeof CallEventSchema>;

/**
 * Internal call outcome payload schema
 */
export const CallOutcomeSchema = z.object({
  status: z.enum(CALL_STATUSES).optional().default("completed"),
  outcome: z.string().min(1, "Outcome is required"),
  duration_seconds: z.number().int().nonnegative().optional().default(0),
  transcript: z.any().optional(),
  recording_url: z.string().url().optional(),
  cost_stt: z.number().nonnegative().optional().default(0),
  cost_llm: z.number().nonnegative().optional().default(0),
  cost_tts: z.number().nonnegative().optional().default(0),
  cost_telephony: z.number().nonnegative().nullable().optional(),
  profile: z.record(z.string(), z.any()).optional(),
  score: z.string().optional(),
  score_reasons: z.any().optional(),
  last_summary: z.string().optional(),
});

export type CallOutcomeInput = z.infer<typeof CallOutcomeSchema>;

/**
 * Internal lead profile payload schema
 */
export const LeadProfileSchema = z.object({
  profile: z.record(z.string(), z.any()).optional().default({}),
  score: z.string().optional(),
  score_reasons: z.any().optional(),
  last_summary: z.string().optional(),
  summary: z.string().optional(),
});

export type LeadProfileInput = z.infer<typeof LeadProfileSchema>;

/**
 * Internal call action payload schema
 */
export const CallActionSchema = z.object({
  action: z.enum([
    "site_visit_booked",
    "site_visit_updated",
    "appointment_booked",
    "appointment_updated",
    "callback_requested",
    "not_interested",
    "dnc_requested",
    "whatsapp_requested",
    "transfer_requested",
  ]),
  payload: z.record(z.string(), z.any()).optional().default({}),
});


export type CallActionInput = z.infer<typeof CallActionSchema>;

export const CreateTestCallSchema = z.object({
  lead_name: z.string().optional(),
  name: z.string().optional(),
  phone: z.string().optional().default("+919999999999"),
  project_interest: z.string().optional(),
  project: z.string().optional(),
  source: z.string().optional().default("website"),
});

export type CreateTestCallInput = z.infer<typeof CreateTestCallSchema>;

export const ListCallbacksQuerySchema = z.object({
  status: z.enum(["scheduled", "dialing", "done", "cancelled", "failed"]).optional(),
  date: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "date must be in YYYY-MM-DD format").optional(),
});

export type ListCallbacksQueryInput = z.infer<typeof ListCallbacksQuerySchema>;

export const CreateInboundCallSchema = z.object({
  call_sid: z.string().min(1, "call_sid is required"),
  stream_sid: z.string().nullable().optional(),
  from: z.string().min(1, "from phone is required"),
  to: z.string().min(1, "to phone is required"),
  direction: z.string().optional().default("inbound"),
  custom_field: z.string().nullable().optional(),
  // start.custom_parameters: an object per the WebSocket protocol page; a provider may send a
  // query string ("k=v&k2=v2"), so both are accepted and normalized to an object.
  custom_parameters: z
    .union([z.record(z.string(), z.any()), z.string()])
    .nullable()
    .optional()
    .transform((v): Record<string, string> => {
      if (!v) return {};
      if (typeof v === "string") {
        return Object.fromEntries(new URLSearchParams(v).entries());
      }
      return Object.fromEntries(Object.entries(v).map(([k, val]) => [k, String(val)]));
    }),
});

export type CreateInboundCallInput = z.infer<typeof CreateInboundCallSchema>;


