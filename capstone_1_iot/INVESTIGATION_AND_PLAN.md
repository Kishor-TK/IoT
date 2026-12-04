# Investigation & Correction Plan: `capstone_1_iot`

## 1. Current State Observed
- **`capstone_1_iot/trace.jsonl`**: Currently records the Campus IoT Motor Nodes workflow (`read_telemetry` on `data/fleet_telemetry.json`, `list_dir`, `query_specs`, and `write_report` to `out/iot_report.md`), not `iot_sensor_log.json` / `read_file` / `audit_report.md`.
- **`capstone_1_iot/tools.py`**: Only defines 4 tools in `TOOL_REGISTRY`:
  1. `list_dir`
  2. `read_telemetry`
  3. `query_specs`
  4. `write_report`
- **Missing Tools**: `compute_mosfet_power_loss` and `rank_maintenance_priority` are not implemented in `tools.py` and are not referenced in `agent.py` (neither in `_llm_decide`'s system prompt schema nor in `_mock_decide`).

---

## 2. Proposed Correction (No Code Changes Made Yet)
1. **Implement the two missing tools in `capstone_1_iot/tools.py`** and register them in `TOOL_REGISTRY`:
   - `compute_mosfet_power_loss(workdir, ...)` — compute conduction/switching power loss for each valid node from its telemetry.
   - `rank_maintenance_priority(workdir, ...)` — rank faulty and quarantined nodes by severity (Vds spikes, thermal faults, brownouts, and `NaN`/corrupt rows).
2. **Update `capstone_1_iot/agent.py`**:
   - Add `compute_mosfet_power_loss` and `rank_maintenance_priority` to the tool schema and instructions in `_llm_decide`.
   - Update `_mock_decide` to invoke both new tools before calling `write_report`.
3. **Add unit tests in `capstone_1_iot/test_tools.py`**:
   - Cover both new tools on valid, faulty, and `NaN`/missing data, then re-run `uv run python capstone_1_iot/agent.py --mock-llm`.
