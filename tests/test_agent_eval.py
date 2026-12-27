"""Pytest entrypoint for ADK automated evaluation suite."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

EVAL_DIR = Path(__file__).parent / "eval"


@pytest.mark.asyncio
@pytest.mark.skipif(
    not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_CLOUD_PROJECT")),
    reason="Set GEMINI_API_KEY or GOOGLE_CLOUD_PROJECT to run live ADK evals.",
)
async def test_playercare_golden_eval_suite() -> None:
    """Run ADK AgentEvaluator against tests/eval/*.test.json using test_config.json."""
    from google.adk.evaluation.agent_evaluator import AgentEvaluator

    await AgentEvaluator.evaluate(
        agent_module="playercare_agent",
        eval_dataset_file_path_or_dir=str(EVAL_DIR),
        num_runs=2,
        print_detailed_results=True,
    )
