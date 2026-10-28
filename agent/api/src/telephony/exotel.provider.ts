import { TelephonyProvider, StartOutboundCallParams } from "./provider.interface";
import { config } from "../config";
import { query } from "../db/index";
import { RoomServiceClient, SipClient } from "livekit-server-sdk";

/**
 * NOT USED: SIP path (TELEPHONY_PROVIDER=exotel). Kept selectable; the live path is
 * ExotelStreamProvider (TELEPHONY_PROVIDER=exotel_stream). See docs/telephony/first-live-call.md.
 *
 * Exotel Telephony Provider implementation using LiveKit Outbound SIP Trunk.
 *
 * Official Documentation:
 * - LiveKit Outbound Calls: https://docs.livekit.io/telephony/making-calls/outbound-calls/
 * - LiveKit SIP Trunk Setup: https://docs.livekit.io/telephony/start/sip-trunk-setup/
 * - Exotel Dynamic SIP Trunking: https://developer.exotel.com/docs/sip-trunking/dynamic-sip-trunking
 * - Exotel SIP Trunking Overview: https://developer.exotel.com/docs/sip-trunking/overview
 */
export class ExotelProvider implements TelephonyProvider {
  public readonly name = "exotel";

  private roomService: RoomServiceClient | null = null;
  private sipClient: SipClient | null = null;

  constructor() {
    if (config.livekitUrl && config.livekitApiKey && config.livekitApiSecret) {
      this.roomService = new RoomServiceClient(
        config.livekitUrl,
        config.livekitApiKey,
        config.livekitApiSecret
      );
      this.sipClient = new SipClient(
        config.livekitUrl,
        config.livekitApiKey,
        config.livekitApiSecret
      );
    }
  }

  /**
   * Checks whether recording consent is logged for the lead before enabling call recording.
   */
  private async hasRecordingConsent(leadId: string, phone: string): Promise<boolean> {
    try {
      const res = await query<{ id: string }>(
        `SELECT id FROM consent_logs 
         WHERE lead_id = $1 OR phone_e164 = $2
         LIMIT 1`,
        [leadId, phone]
      );
      return res.rows.length > 0;
    } catch {
      try {
        const res = await query<{ id: string }>(
          `SELECT id FROM consent_logs WHERE lead_id = $1 LIMIT 1`,
          [leadId]
        );
        return res.rows.length > 0;
      } catch {
        return false;
      }
    }
  }

  /**
   * Initiates an outbound telephone call via LiveKit Outbound SIP Trunk (Mode A).
   */
  public async startOutboundCall(params: StartOutboundCallParams): Promise<{ providerCallId: string }> {
    const { callId, lead } = params;
    const roomName = `room-${callId}`;

    // 0. Safety Check: Dev allowlist enforcement
    if (!config.isProduction) {
      const isAllowlisted = config.dialAllowlist.includes(lead.phone_e164);
      if (!isAllowlisted) {
        throw new Error(
          `DEV_ALLOWLIST_BLOCKED: Phone ${lead.phone_e164} is not on DIAL_ALLOWLIST in ${config.nodeEnv} environment.`
        );
      }
    }

    // 1. Consent Check: Record ONLY when consent has been logged
    const isConsentLogged = await this.hasRecordingConsent(lead.id, lead.phone_e164);

    // 2. Ensure LiveKit room exists with metadata designating this as a telephony call
    if (this.roomService) {
      try {
        await this.roomService.createRoom({
          name: roomName,
          emptyTimeout: 300,
          metadata: JSON.stringify({
            call_id: callId,
            phone: lead.phone_e164,
            lead_name: lead.name,
            channel: "telephony",
            enable_recording: isConsentLogged,
          }),
        });
      } catch (err: any) {
        if (!err.message?.includes("already exists")) {
          console.warn(`[ExotelProvider] LiveKit room create warning: ${err.message}`);
        }
      }
    }

    // 3. Mode A: LiveKit SIP Outbound Trunk
    if (!config.livekitSipTrunkId) {
      throw new Error("LIVEKIT_SIP_TRUNK_ID is not set");
    }

    if (!this.sipClient) {
      throw new Error(
        "LiveKit SipClient is not initialized. Ensure LIVEKIT_URL, LIVEKIT_API_KEY, and LIVEKIT_API_SECRET are set."
      );
    }

    const sipRingTimeout = parseInt(process.env.SIP_RING_TIMEOUT_SECONDS || "45", 10);

    try {
      const sipParticipant = await this.sipClient.createSipParticipant(
        config.livekitSipTrunkId,
        lead.phone_e164,
        roomName,
        {
          participantIdentity: `sip-${callId}`,
          participantName: lead.name,
          fromNumber: config.exotelCallerId || undefined,
          waitUntilAnswered: true,
          ringingTimeout: sipRingTimeout,
          participantMetadata: JSON.stringify({
            call_id: callId,
            phone: lead.phone_e164,
            channel: "telephony",
            enable_recording: isConsentLogged,
          }),
        }
      );

      const providerCallId =
        sipParticipant.sipCallId || sipParticipant.participantId || `exotel_sip_${callId}`;

      // Log call event
      await query(
        `INSERT INTO call_events (call_id, type, payload_json)
         VALUES ($1, 'sip_dial_initiated', $2)`,
        [
          callId,
          JSON.stringify({
            sip_trunk_id: config.livekitSipTrunkId,
            phone: lead.phone_e164,
            provider_call_id: providerCallId,
            recording_enabled: isConsentLogged,
            wait_until_answered: true,
            ringing_timeout_seconds: sipRingTimeout,
          }),
        ]
      );

      return { providerCallId };
    } catch (err: any) {
      console.error(`[ExotelProvider] LiveKit createSipParticipant error:`, err.message);
      throw new Error(`Failed to place outbound SIP call via LiveKit: ${err.message}`);
    }
  }

  /**
   * Terminates an active call.
   */
  public async hangup(providerCallId: string): Promise<void> {
    if (this.roomService) {
      try {
        // If room name matches callId pattern
        const roomName = providerCallId.startsWith("room-")
          ? providerCallId
          : `room-${providerCallId.replace(/^exotel_sip_/, "")}`;
        await this.roomService.deleteRoom(roomName);
      } catch (err: any) {
        console.warn(`[ExotelProvider] Error deleting room for call ${providerCallId}:`, err.message);
      }
    }
  }
}
