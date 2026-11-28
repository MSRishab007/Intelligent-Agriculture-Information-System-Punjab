# Agent card: `smart_router_agent` and the orchestrator

**Owner:** S Rishab · **Code:** `run.py`, `agents/smart_router_agent.py` · **Pipeline stages:** 0 and 5

## 1. Scope

Every input to the pipeline: command-line questions and commands (`--input`, `--query`), URLs, and
local files (`.pdf`, `.txt`, `.xlsx`, `.json`, images). With no input, `run.py` runs all five stages in order.

## 2. Responsibility, inputs and outputs

- **Routing (stage 0).** Decides whether an input is a question, a single-agent ingestion task or a full
  run. URLs are probed by `Content-Type` and extension (PDF, workbook and JSON links are downloaded to
  `data/`); PDFs are checked for Gurmukhi in their first pages; questions go to the query agent.
- **Orchestration.** Runs the stages, records a status per stage (COMPLETE, PARTIAL, FAILED, RECOVERED)
  and applies the fallbacks: price API to cache, live page to snapshot, font map to Tesseract, vector
  store to keyword retrieval.
- **Logging.** One row per input in `logs/automation_log.csv` (agent, status, fallback, manual
  intervention, seconds) and one entry per tool call in `logs/trajectories.jsonl`; LangSmith traces
  when `LANGSMITH_API_KEY` is set.
- **Summary (stage 5).** Combines the cited facts retrieved from the store into a readable answer.

**Output:** a routing plan (`mode`, `target_agent`, `detected_type`, `is_gurmukhi`, reasoning), stage
statuses and logs, and the stage-5 summary.

## 3. Models and tools

| Step | Tool | Decided by |
|---|---|---|
| File, URL and script detection | extension, magic bytes, `Content-Type`, Gurmukhi code-point count (≥ 5) | Code |
| Stage selection and fallbacks | fixed rules in `run.py` | Code |
| Ambiguous free-text commands | SmolLM3-3B, no-reasoning mode | Model |
| Stage-5 summary | SmolLM3-3B + PAU QLoRA adapter (`QLoRAOutputSummarizer`) | Model |

Fixed routing was chosen over an LLM planner because the source types are known in advance and a
routing error costs a whole stage; rules are also auditable.

## 4. Measured results

- Tool selection 0.98 (41 of 42 calls) and task completion 1.00 (12 of 12 runs) on the end-to-end
  trajectories in `eval/cases/e2e_cases.json`.
- Automation rate 1.00: all 54 logged inputs completed without manual intervention, 30 of them through
  an automatic fallback. A full CPU run takes about 71 s.
