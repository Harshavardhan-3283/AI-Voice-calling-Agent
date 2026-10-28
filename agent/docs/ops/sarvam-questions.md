# Sarvam Technical & Billing Questions

Open questions for Sarvam support. Record the answer and date under each question.

---

### Question 1: Is prompt caching active on the 105B chat models?
* **Context**: The pricing page (checked 2026-10-20) lists sarvam-105b / sarvam-105b-conversations at
  ₹15 per 1M input tokens, ₹5 per 1M cached input tokens and ₹60 per 1M output tokens.
  On 2026-10-20 we sent requests to `POST https://api.sarvam.ai/v1/chat/completions`
  (`agent/scripts/llm_cache_probe.py`):
  - a 3-turn conversation with the same ~1.8k-token system prompt first and ~0.9k tokens of tool definitions
    (2,748 / 2,810 / 2,862 input tokens);
  - the identical request twice, one second apart, on `sarvam-105b-conversations` (1,825 tokens) and on
    `sarvam-105b` (1,821 tokens).
  Every response had `usage.prompt_tokens_details: null`; no cached-token count was reported.
* **Questions**:
  1. Is prompt (prefix) caching enabled for `sarvam-105b` and `sarvam-105b-conversations` on our account?
     Is it automatic, or does it need a request parameter or account setting?
  2. What is the minimum prefix length, and how long does a cached prefix stay valid?
  3. Where are cached tokens reported: in the API response (e.g. `usage.prompt_tokens_details.cached_tokens`),
     or only on the billing dashboard?
  4. For past usage on our account, were any input tokens billed at the ₹5 cached rate?
* **Why it matters**: The per-call LLM cost model assumes either all input at ₹15 or the system prompt at ₹5.
  Until confirmed, cost reports bill every input token at ₹15 (`agent/metrics_tracker.py`).
* **Status (2026-10-20)**: Sarvam support acknowledged and assigned a teammate. They asked for the account /
  organisation name and the billing email (owner to reply; do not store them in this repo). Expected reply
  within 2 business days of receiving those details.
* **Answer**: _pending_
