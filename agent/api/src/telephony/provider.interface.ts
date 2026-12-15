export interface OutboundCallLead {
  id: string;
  name: string;
  phone_e164: string;
  tenant_id: string;
}

export interface OutboundCallAgentConfig {
  id: string;
  name: string;
  voice: string;
  systemPrompt: string;
  projectName: string;
  companyName: string;
}

export interface StartOutboundCallParams {
  callId: string;
  lead: OutboundCallLead;
  agentConfig: OutboundCallAgentConfig;
  /** Optional E.164 caller ID overriding the global VOBIZ_FROM_NUMBER default. */
  fromNumber?: string | null;
}

export interface ProviderCallDetails {
  status: string;
  durationSeconds?: number;
}

export interface TelephonyProvider {
  name: string;
  startOutboundCall(params: StartOutboundCallParams): Promise<{ providerCallId: string }>;
  hangup(providerCallId: string): Promise<void>;
  /** Read-only call details used to reconcile calls whose API request timed out. */
  getCallDetails?(providerCallId: string): Promise<ProviderCallDetails | null>;
}
