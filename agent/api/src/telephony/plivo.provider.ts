import { TelephonyProvider, StartOutboundCallParams } from "./provider.interface";

/**
 * Plivo telephony provider implementation.
 * TODO: Implement Plivo Voice API outbound call initiation:
 * Endpoint: POST https://api.plivo.com/v1/Account/{auth_id}/Call/
 * Parameters:
 *   - from: Plivo caller number
 *   - to: Lead phone number E.164
 *   - answer_url: XML/WebSocket endpoint for LiveKit WebRTC bridging
 *   - callback_url: Webhook for status callbacks
 */
export class PlivoProvider implements TelephonyProvider {
  public readonly name = "plivo";

  public async startOutboundCall(params: StartOutboundCallParams): Promise<{ providerCallId: string }> {
    // TODO: Connect to Plivo Voice API using PLIVO_AUTH_ID and PLIVO_AUTH_TOKEN
    console.log(`[PlivoProvider TODO] Initiating outbound call to ${params.lead.phone_e164}`);
    throw new Error("PlivoProvider is not yet implemented in Phase 1. Use TELEPHONY_PROVIDER=mock.");
  }

  public async hangup(providerCallId: string): Promise<void> {
    // TODO: Issue hangup request to Plivo API
    console.log(`[PlivoProvider TODO] Terminating call ${providerCallId}`);
  }
}
