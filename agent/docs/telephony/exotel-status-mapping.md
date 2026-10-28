# Exotel Telephony Status Mapping

This document details the mapping between Exotel telephony call status callback values and internal platform statuses for the Telugu Real Estate Voice Agent.

## Verification Sources
All status values, parameters, and meanings below have been verified against official Exotel documentation opened and inspected in full:
- **Exotel StatusCallback API Reference**: `https://developer.exotel.com/docs/voice-v1/api-reference/status-callback`
- **Exotel Call Details API Reference**: `https://developer.exotel.com/docs/voice-v1/api-reference/call-details`

---

## Final Status Mapping Table

| Exotel value | Documented meaning | Our status |
| :--- | :--- | :--- |
| `completed` | The call conversation ended normally. ConversationDuration contains billed talk time. | `completed` |
| `failed` | The call failed to connect due to network route failure, telecom error, or invalid destination number. | `failed` |
| `busy` | The callee's device returned a busy signal or the callee rejected the incoming call. | `busy` |
| `no-answer` | The call rang at the destination until the ringing timeout elapsed without being answered. | `no-answer` |
| `answered` | EventType/status emitted when the callee answers the call and media connection establishes. | `answered` |
| `in-progress` | The call is active and currently in progress between parties (connected call). | `answered` |
| `ringing` | Emitted when destination device begins ringing (SIP/telephony ringing state). | `ringing` |
| `queued` | The call request is accepted by the telephony provider and queued for dispatch. | `queued` |
| `canceled` / `cancelled` | The call was canceled prior to connecting with the callee. | `failed` |
| *Unknown / unmapped value* | Any undocumented or unrecognized status string received from provider. | *Unchanged* (logged at WARN, raw payload recorded in `call_events`) |

---

## Key Correction: `in-progress` Mapping

In the earlier implementation, `in-progress` was erroneously mapped to `ringing`. 

### Documented Telephony Behavior
According to Exotel's documentation:
- When a call is placed, it is first `queued`, then moves to `ringing` while awaiting callee pickup.
- Once the callee answers, Exotel emits `EventType: "answered"` or reports status as `in-progress` in call details and legs.
- `in-progress` signifies an active, connected call with live bidirectional audio, **not** ringing.
- Mapping `in-progress` to `ringing` caused false ringing logs after callee pickup.

### Corrected Platform Behavior
- `ringing` maps strictly to platform status `ringing` and logs `dial_to_ringing_ms`.
- `in-progress`, `in_progress`, and `answered` map strictly to platform status `answered`, recording `answered_at` timestamp and `time_to_answer_ms`.

---

## Unknown Status Handling (R2.4)

When Exotel or an external carrier delivers a callback with an unrecognized status value:
1. **Log Warning**: Logged at `WARN` level (`[Telephony Webhook] WARN: Unknown status value '...' received...`).
2. **Event Capture**: The raw payload and status value are immediately stored in the database table `call_events` under event type `telephony_unknown_status`.
3. **No Status Mutation**: The call record in the `calls` table retains its existing status and outcome.
4. **Idempotent HTTP Response**: Webhook endpoint returns HTTP 200 with `{ "ignored": true, "reason": "unknown_status" }`.
