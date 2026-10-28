# LiveKit + Exotel Outbound SIP Trunk Setup Guide

> **Not used.** The SIP path (`TELEPHONY_PROVIDER=exotel`) is kept selectable but is not the live path.
> The live path is the Exotel Voicebot stream: see `docs/telephony/first-live-call.md` and `docs/telephony/exotel-voicebot-flow.md`.

This document describes how to configure LiveKit Cloud's Outbound SIP Trunk to route calls through Exotel's telephony network into the Indian Public Switched Telephone Network (PSTN).

## Verification Sources
All configuration parameters and API specifications in this guide have been verified against official documentation opened and read in full:
- **LiveKit SIP Trunk Setup Guide**: `https://docs.livekit.io/telephony/start/sip-trunk-setup/`
- **LiveKit Outbound Calls Guide**: `https://docs.livekit.io/telephony/making-calls/outbound-calls/`
- **LiveKit SIP API Reference**: `https://docs.livekit.io/sip/api/`
- **Exotel Dynamic SIP Trunking API**: `https://developer.exotel.com/docs/sip-trunking/dynamic-sip-trunking`
- **Exotel SIP Trunking Overview**: `https://developer.exotel.com/docs/sip-trunking/overview`

---

## 1. Values Required from Exotel

Based on the opened Exotel Dynamic SIP Trunking documentation:

| Parameter | Documentation Source | Description | Example / Format |
| :--- | :--- | :--- | :--- |
| **SIP Address / Domain** | Exotel Dynamic SIP Trunking API (`domain_name`) | The SIP URI domain of the Exotel trunk endpoint | `<ACCOUNT_SID>.pstn.exotel.com` |
| **Auth Username** | Exotel Credentials API (`user_name`) | SIP Digest authentication username | `<EXOTEL_SIP_USERNAME>` |
| **Auth Password** | Exotel Credentials API (`password`) | SIP Digest authentication password | `<EXOTEL_SIP_PASSWORD>` |
| **Caller ID Number** | Exotel Phone Numbers API (`phone_numbers`) | Active Exotel virtual number (ExoPhone) assigned to your account | `+91XXXXXXXXXX` (E.164) |

---

## 2. LiveKit Outbound Trunk Creation

### Option A: Using the LiveKit CLI (`lk`)

1. Create a trunk configuration file named `exotel-trunk.json` with placeholders:

```json
{
  "name": "Exotel Outbound Trunk",
  "address": "<EXOTEL_SIP_DOMAIN_OR_IP>",
  "numbers": ["<EXOTEL_CALLER_ID_E164>"],
  "authUsername": "<EXOTEL_SIP_USERNAME>",
  "authPassword": "<EXOTEL_SIP_PASSWORD>"
}
```

2. Execute the LiveKit CLI command (reads project credentials from environment variables):

```bash
export LIVEKIT_URL="<YOUR_LIVEKIT_URL>"
export LIVEKIT_API_KEY="<YOUR_LIVEKIT_API_KEY>"
export LIVEKIT_API_SECRET="<YOUR_LIVEKIT_API_SECRET>"

lk sip outbound create exotel-trunk.json
```

Output will display the newly created SIP trunk:
```
SIP Outbound Trunk ID: ST_xxxxxxxxxxxx
Name: Exotel Outbound Trunk
Address: <EXOTEL_SIP_DOMAIN_OR_IP>
```

### Option B: Using LiveKit Server SDK (Node.js / TypeScript)

```typescript
import { SipClient } from "livekit-server-sdk";

const sipClient = new SipClient(
  process.env.LIVEKIT_URL!,
  process.env.LIVEKIT_API_KEY!,
  process.env.LIVEKIT_API_SECRET!
);

const trunk = await sipClient.createSipOutboundTrunk(
  "Exotel Outbound Trunk",
  process.env.EXOTEL_SIP_DOMAIN!,
  [process.env.EXOTEL_CALLER_ID!],
  {
    authUsername: process.env.EXOTEL_SIP_USER!,
    authPassword: process.env.EXOTEL_SIP_PASSWORD!,
  }
);

console.log("Trunk created with ID:", trunk.sipTrunkId);
```

---

## 3. Environment Variable Configuration

Take the returned `sipTrunkId` (e.g., `ST_abc123456789`) and set it in your root `.env` file:

```env
LIVEKIT_SIP_TRUNK_ID=ST_xxxxxxxxxxxx
```

When `LIVEKIT_SIP_TRUNK_ID` is set, `ExotelProvider.startOutboundCall()` automatically invokes LiveKit `createSipParticipant()` with `waitUntilAnswered: true`.

---

## 4. Undocumented Exotel Details & Support Questions

Certain aspects of connecting third-party WebRTC/cloud platforms (such as LiveKit Cloud) to Exotel SIP trunks are:

**NOT DOCUMENTED** in Exotel's public developer portal. Specifically, dynamic IP whitelisting for cloud providers and mandatory SIP headers for caller identity verification are not specified.

### Questions to Send to Exotel Support:
1. **SIP Termination Endpoint**: What is the exact FQDN and port (e.g. 5060 UDP/TCP or 5061 TLS) for outbound SIP termination originating from LiveKit Cloud into the Indian PSTN?
2. **IP Whitelisting vs Digest Auth**: Does our account require static IP whitelisting on Exotel's firewall (`whitelisted-ips`), or is SIP digest authentication (`user_name` + `password`) sufficient for outbound trunk authorization?
3. **Audio Codecs**: Which audio codec is prioritized or mandatory on the Exotel PSTN gateway (e.g. G.711 A-law / PCMA, G.711 U-law / PCMU, or Opus)?
4. **Caller ID Headers**: Does Exotel expect the caller ID in the `From` URI header, `P-Asserted-Identity` (PAI), or `Remote-Party-ID` (RPID)?
5. **Session Ring Timeout**: What is Exotel's gateway maximum ring timeout before an outbound SIP call is dropped with SIP 408 (Request Timeout) or 480 (Temporarily Unavailable)?
