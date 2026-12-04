"""Entrypoint for the Campus IoT Motor Nodes Fault Diagnostic Agent."""

from __future__ import annotations

import json
from capstone_1_iot.agent import run_agent


if __name__ == "__main__":
    result = run_agent(
        goal="Diagnose IoT fleet overvoltage and thermal anomalies.",
        mock_llm=True,
    )
    print(json.dumps(result, indent=2))
