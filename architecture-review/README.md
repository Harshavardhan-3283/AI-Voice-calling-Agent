# Architecture Review Index & Rendering Guide

This folder contains a read-only principal-architect audit of the current **AI Voice Calling Agent** implementation in `AI-Voice-calling-Agent`. Every diagram and finding traces directly to verified source files, database schemas, and runtime call paths.

## Deliverables

| File | Description | Diagram Type |
|---|---|---|
| [01-end-to-end-call-pipeline.mmd](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/architecture-review/01-end-to-end-call-pipeline.mmd) | Complete lifecycle from lead origination, CRM sync, BullMQ dialer, dial gates, Vobiz call setup, audio streaming, runtime agent, AI providers, and call outcome/CRM outbox persistence. | Mermaid Flowchart |
| [02-training-room-data-flow.mmd](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/architecture-review/02-training-room-data-flow.mmd) | Training Room Steps 01, 02, and 03 from React portal (`TrainingRoomPage.tsx`) through FastAPI, Voice API Postgres, Vobiz `CallStreamSession` vs LiveKit `entrypoint()` divergence, `TrainingSpec`, `validate_response_claims()`, and `normalize_speech()`. | Mermaid Flowchart |
| [03-realtime-conversation-lifecycle.mmd](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/architecture-review/03-realtime-conversation-lifecycle.mmd) | Real-time media, VAD, `saaras:v4` STT, explicit language switching, `turn_id` fencing, interruption vs short-acknowledgement classification, mid-generation utterance merge, hold state, split silence timers, and disconnect handling. | Mermaid Sequence Diagram |
| [04-provider-and-audio-pipeline.mmd](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/architecture-review/04-provider-and-audio-pipeline.mmd) | Exact Vobiz 8kHz G.711 mu-law <-> PCM16 transport, `SarvamSTTProvider` (`saaras:v4`), `SarvamLLMProvider` (`sarvam-105b-conversations`), `CartesiaTTSProvider` (`sonic-3.6`), and gated `CartesiaWithSarvamFallback`. | Mermaid Flowchart |
| [05-architecture-findings.md](file:///C:/Users/GAGAN-APS/Documents/voice/AI-Voice-calling-Agent/architecture-review/05-architecture-findings.md) | Principal engineer findings covering execution trace, file/function map, database schemas, blocker audit (`B1`–`B6`), missing integrations, unverified live PSTN behaviours, and investigation roadmap. | Markdown Report |

## Legend

- **Green nodes**: Verified implemented and connected in the primary execution path.
- **Amber nodes**: Partially implemented, path-dependent, or awaiting live carrier verification.
- **Red nodes**: Confirmed blocker, missing parity link, or unimplemented runtime integration.
- **Grey nodes**: External services, databases, Redis queues, or AI provider endpoints.
- **Dashed arrows**: Asynchronous callbacks/outbox jobs, optional fallbacks, or secondary/degraded code paths (labeled inline).

## How to Render `.mmd` Files

1. **VS Code / Cursor / Antigravity IDE**: Install a Mermaid preview extension (e.g., *Markdown Preview Mermaid Support* or *Mermaid Preview*) and open any `.mmd` file or preview pane.
2. **Mermaid Live Editor**: Open [https://mermaid.live](https://mermaid.live) and paste the contents of any `.mmd` file.
3. **CLI Export (SVG / PNG)**:
   ```bash
   npx -y @mermaid-js/mermaid-cli -i architecture-review/01-end-to-end-call-pipeline.mmd -o architecture-review/01-end-to-end-call-pipeline.svg
   ```
4. **GitHub / GitLab Web UI**: Wrap or view `.mmd` files natively in GitHub file view (GitHub renders `.mmd` files automatically).
