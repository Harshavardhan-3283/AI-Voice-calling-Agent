import { TelephonyProvider, StartOutboundCallParams, TransferCallParams, TransferCallResult } from "./provider.interface";
import { config } from "../config";
import crypto from "crypto";

export type MockOutcomeSimulation = "completed" | "answered" | "no-answer" | "busy" | "failed";

export interface MockProviderOptions {
  webhookUrl?: string;
  defaultOutcome?: MockOutcomeSimulation;
  fastForTesting?: boolean;
  simulateTransferFailure?: string | null;
}

export class MockProvider implements TelephonyProvider {
  public readonly name = "mock";
  private webhookUrl: string;
  private defaultOutcome: MockOutcomeSimulation;
  private fastForTesting: boolean;
  private simulateTransferFailure: string | null;
  private activeSimulations = new Map<string, NodeJS.Timeout[]>();

  constructor(options: MockProviderOptions = {}) {
    this.webhookUrl =
      options.webhookUrl || `http://localhost:${config.port}/webhooks/telephony/status`;
    this.defaultOutcome = options.defaultOutcome || "completed";
    this.fastForTesting = options.fastForTesting ?? true;
    this.simulateTransferFailure = options.simulateTransferFailure ?? null;
  }

  public async startOutboundCall(params: StartOutboundCallParams): Promise<{ providerCallId: string }> {
    const providerCallId = `mock_call_${Date.now()}_${crypto.randomBytes(4).toString("hex")}`;
    if (process.env.DEBUG_TELEPHONY === "true") {
      console.log(`[MockProvider] Initiating simulated outbound call to ${params.lead.phone_e164} for call ${params.callId}`);
    }

    // Initiate simulated provider event lifecycle in background
    this.scheduleCallLifecycle(providerCallId, this.defaultOutcome);

    return { providerCallId };
  }

  public async transferCall(params: TransferCallParams): Promise<TransferCallResult> {
    if (this.simulateTransferFailure) {
      return { ok: false, reason: this.simulateTransferFailure };
    }
    if (!/^\+[1-9]\d{6,14}$/.test((params.targetNumber || "").trim())) {
      return { ok: false, reason: "invalid_destination" };
    }
    return { ok: true };
  }

  public async hangup(providerCallId: string): Promise<void> {
    const timers = this.activeSimulations.get(providerCallId);
    if (timers) {
      timers.forEach(clearTimeout);
      this.activeSimulations.delete(providerCallId);
    }
    await this.postWebhookStatus({
      provider_call_id: providerCallId,
      status: "completed",
      duration_seconds: 5,
    });
  }

  private scheduleCallLifecycle(providerCallId: string, outcome: MockOutcomeSimulation): void {
    const timers: NodeJS.Timeout[] = [];
    const scale = this.fastForTesting ? 0.05 : 1.0;

    // 1. Ringing event (100ms - 500ms)
    const ringingDelay = 200 * scale;
    timers.push(
      setTimeout(async () => {
        await this.postWebhookStatus({
          provider_call_id: providerCallId,
          status: "ringing",
        });
      }, ringingDelay)
    );

    // 2. Terminal or Next Status event
    if (outcome === "no-answer" || outcome === "busy" || outcome === "failed") {
      const terminalDelay = (800 + Math.random() * 400) * scale;
      timers.push(
        setTimeout(async () => {
          await this.postWebhookStatus({
            provider_call_id: providerCallId,
            status: outcome,
          });
          this.activeSimulations.delete(providerCallId);
        }, terminalDelay)
      );
    } else {
      // Answered
      const answerDelay = 600 * scale;
      timers.push(
        setTimeout(async () => {
          await this.postWebhookStatus({
            provider_call_id: providerCallId,
            status: "answered",
          });
        }, answerDelay)
      );

      // Completed
      const completeDelay = (1500 + Math.random() * 500) * scale;
      timers.push(
        setTimeout(async () => {
          await this.postWebhookStatus({
            provider_call_id: providerCallId,
            status: "completed",
            duration_seconds: Math.round(completeDelay / 1000),
          });
          this.activeSimulations.delete(providerCallId);
        }, completeDelay)
      );
    }

    this.activeSimulations.set(providerCallId, timers);
  }

  public async postWebhookStatus(payload: {
    provider_call_id: string;
    status: string;
    duration_seconds?: number;
    recording_url?: string;
  }): Promise<void> {
    try {
      await fetch(this.webhookUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "x-telephony-secret": config.telephonyWebhookSecret,
        },
        body: JSON.stringify(payload),
      });
    } catch {
      // During tests or server startup, ignore network fetch failure if server isn't listening yet
    }
  }
}
