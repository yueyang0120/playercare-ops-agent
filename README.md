# PlayerCare Ops Agent

A synthetic, production-styled **Gaming Player Support & Refund Operations** multi-agent system built with the **Google Agent Development Kit (ADK)**.

> All orders, players, and virtual items in this repository are strictly fictional toy data.

## Architecture

```text
Player Message
  └─▶ PlayerCarePlugin (before_model: injection block + PII redaction)
        └─▶ SequentialAgent: playercare_ops_coordinator
              ├─ 1. triage_agent          (gemini-2.5-flash-lite, structured TriageSummary)
              ├─ 2. ParallelAgent: investigation_agent (gemini-2.5-flash)
              │     ├─ order_investigator  -> get_order_status, check_item_consumption
              │     └─ policy_investigator -> check_refund_policy
              └─ 3. resolution_agent      (gemini-2.5-pro, include_contents="none")
                    ├─ issue_refund (FunctionTool with HITL require_confirmation >= 100 USD)
                    ├─ PreloadMemoryTool (long-term player preference recall)
                    └─ after_agent_callback -> async background memory consolidation
```

## Key AgentOps Features

- **Tool Design**: Explicit Pydantic + Enum validation (`schemas.py`), Google-style docstrings, `verb_object` names, and structured errors with `recovery_instruction`.
- **Context & Memory**: Dedicated `prompt.py` constitution, `EventsCompactionConfig`, stateless `resolution_agent` (`include_contents="none"`), persistent `VertexAiSessionService` / `DatabaseSessionService` + `VertexAiMemoryBankService` factory, and async background memory writes.
- **Orchestration & Safety**: 3-tier config-driven model routing, code-enforced guardrails in `PlayerCarePlugin`, Gemini safety settings, and conditional Human-in-the-Loop confirmation (`adk_request_confirmation` + `ResumabilityConfig`).
- **Observability**: Structured JSON logging + ADK `LoggingPlugin`, correlated `tool_intent` / `tool_outcome` events with `call_id` and `latency_ms`, OpenTelemetry `CloudTraceSpanExporter`, and active PII scrubbing (Cloud DLP + regex fallback).
- **Evaluation & CI/CD**: Golden ADK eval suite (`tests/eval/*.test.json` + `test_config.json`), `pytest` + `AgentEvaluator`, Terraform IaC (`terraform/`), `cloudbuild.yaml`, and `.github/workflows/ci.yml`.

## Quick Start

```bash
cp .env.example .env
# Fill in GOOGLE_CLOUD_PROJECT or GEMINI_API_KEY

# Run offline unit tests
pytest tests/test_tools_and_plugins.py

# Run ADK interactive web UI (with tracing)
adk web --trace_to_cloud

# Run ADK evaluation suite
adk eval playercare_agent tests/eval/playercare_basic.test.json \
  --config_file_path=tests/eval/test_config.json \
  --print_detailed_results
```

## Deployment

- **Agent Runtime (ADK / Agents CLI)**:
  ```bash
  agents-cli deploy --deployment-target agent_runtime --region us-west1
  ```
- **Cloud Run + Terraform**:
  See `terraform/` and `cloudbuild.yaml` (all secrets referenced via Google Cloud Secret Manager; never commit `.env`).
