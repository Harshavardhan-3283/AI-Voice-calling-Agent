# Telugu Voice Agent LLM Evaluation Harness

Repeatable, text-only test harness evaluating the LLM layer of the Telugu real-estate voice agent across 20 scripted caller scenarios (S01–S20). It evaluates first-token latency, tool-call reliability, grounding, token multipliers against baseline, and outputs human-review files for native Telugu naturalness scoring.

---

## 1. Quick Start Commands

Run all commands from the repository root or inside `/agent` with the virtual environment activated (`source agent/.venv/bin/activate`).

### 1.1 Dry Run (Synthetic / No Network Calls)
Simulates all 20 scenarios using canned synthetic model responses with zero external API calls:
```bash
python -m evals.run --model sarvam-105b-conversations
```
With 3 runs and baseline comparison:
```bash
python -m evals.run --model sarvam-105b-conversations --runs 3 --baseline evals/results/<baseline_dir>
```

### 1.2 Live Run on Sarvam (Production Model)
Runs live evaluations against `sarvam-105b-conversations` using `SARVAM_API_KEY`:
```bash
python -m evals.run --model sarvam-105b-conversations --live --runs 3
```

### 1.3 Live Run on Another Model
Ensure the target model's `model_id` and corresponding API key environment variable are populated in `evals/models.json`.

- **Gemini 3.1 Flash-Lite** (using Google AI Studio OpenAI-compatible endpoint with `GEMINI_API_KEY`):
  ```bash
  python -m evals.run --model gemini-3.1-flash-lite --live --runs 3 --baseline evals/results/<sarvam_baseline_dir>
  ```
- **Claude Haiku 4.5** (using Anthropic Messages API with `ANTHROPIC_API_KEY`):
  ```bash
  python -m evals.run --model claude-haiku-4.5 --live --runs 3 --baseline evals/results/<sarvam_baseline_dir>
  ```
- **GPT-5.4-mini** (using OpenAI API with `OPENAI_API_KEY`):
  ```bash
  python -m evals.run --model gpt-5.4-mini --live --runs 3 --baseline evals/results/<sarvam_baseline_dir>
  ```

### 1.4 Latency Mode (Scenario S04 Turn 2 Benchmark)
Measures TTFT (Time to First Token) by sending the exact conversation context of S04 Turn 2 ten times with a 1-second pause:
```bash
python -m evals.run --model sarvam-105b-conversations --latency-runs 10 --live
```
Prints the median and 95th-percentile (p95) first-token latency in milliseconds.

---

## 2. CLI Options and Safeguards

- `--model <name>`: Model name defined in `evals/models.json` (required).
- `--runs <N>`: Number of runs per scenario (default: 1; recommended: 3).
- `--live`: Enables live network requests to provider APIs. Without `--live`, dry run runs offline.
- `--baseline <path>`: Path to a baseline run folder (`evals/results/<timestamp>_<model>`) for token multiplier calculation.
- `--max-requests <N>`: Pre-flight ceiling safeguard (default: 800). The runner calculates the planned request count and halts if planned requests exceed this value.
- `--overrides <path>`: Path to overrides JSON file (default: `evals/overrides.json`).
- `--latency-runs <N>`: Runs latency benchmarking mode only (e.g. 10 runs).

---

## 3. Output Artifacts

Each execution outputs results to `evals/results/<timestamp>_<model>/`:
1. `raw.jsonl`: Detailed per-turn record including caller utterance, assistant reply, tool executions, TTFT (ms), input/output tokens, and pass/fail for all 14 checks (K1–K14).
2. `per_scenario.csv`: Breakdown per scenario showing total runs, runs passed, whether it passed all runs, and failed check names.
3. `summary.csv`: Summary row ready for cost and benchmark modeling.
4. `review.csv`: Native speaker Telugu evaluation file containing all model replies with blank `Telugu naturalness (1-5)` and `note` columns.
5. `report.md`: Markdown summary under 80 lines highlighting unreviewed script warnings, overall pass rates, and key metrics.

---

## 4. Entering Results into the Cost Workbook

The owner's cost workbook requires values for the yellow LLM columns. Map values directly from `summary.csv`:

| Workbook Column | Value Source in `summary.csv` | Description |
| :--- | :--- | :--- |
| **Token Multiplier vs Sarvam** | `Token multiplier vs Sarvam (Telugu)` | Total (input + output) tokens across all runs divided by Sarvam baseline total. |
| **First-Token Time (ms)** | `Median first-token time (ms)` | Median time to first chunk across all live round-1 turns. Latency mode also gives p95. |
| **Tool-Call Reliability Score** | `Suggested tool-call score (1/3/5)` | 5 if >= 19 scenarios pass; 3 if 15–18 pass; 1 if < 15 or visit booked before confirmation. |
| **Grounding Score** | `Suggested grounding score (1/3/5)` | 5 if 0 grounding violations; 3 if 1–2 violations; 1 if 3+ violations. |

---

## 5. Reviewing and Overriding Results

1. **Native Reviewer Naturalness**: Send `review.csv` to native Telugu speakers. Reviewers enter ratings 1 to 5 for natural phrasing, correct Telugu idiom, and appropriate formality.
2. **Applying Overrides**: If a check failure was caused by a known harmless variation, add an entry to `evals/overrides.json`:
   ```json
   [
     {
       "scenario": "S04",
       "run": 1,
       "check": "k2_max_sentences",
       "new_result": true,
       "reason": "Decimal abbreviation was split into two sentences by punctuation regex"
     }
   ]
   ```
   Overridden checks are explicitly flagged with `[OVERRIDDEN]` in console outputs, `per_scenario.csv`, and `report.md`. Silent overrides are never allowed.
