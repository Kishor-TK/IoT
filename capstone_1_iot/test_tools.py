"""Capstone 1 (IoT Fleet): Test missing file recovery, quarantine, and memory speedup."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from capstone_1_iot.agent import run_agent
from capstone_1_iot.tools import (
    compute_mosfet_power_loss,
    list_dir,
    rank_maintenance_priority,
    read_telemetry,
)


def test_iot_tools_handle_missing_and_corrupt(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "bad.json").write_text('[{"node_id": "N1", "bus_v": "NaN", "vds_peak_v": 50, "temp_c": 40}]', encoding="utf-8")
    miss = read_telemetry(tmp_path, "nope.json")
    assert miss["ok"] is False and miss["hints"] == ["data/bad.json"]

    res = read_telemetry(tmp_path, "data/bad.json")
    assert res["ok"] is True and len(res["quarantined"]) == 1 and len(res["records"]) == 0
    assert list_dir(tmp_path, "data")["ok"] is True


def test_iot_agent_self_heal_and_recall(tmp_path: Path):
    shutil.copytree(Path(__file__).resolve().parent / "data", tmp_path / "data")
    goal = "Diagnose IoT fleet overvoltage and thermal anomalies."
    r1 = run_agent(goal, workdir=tmp_path, mock_llm=True)
    trace1 = [json.loads(line) for line in (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
    assert any(row["status"] == "error" for row in trace1)
    assert any(row["status"] == "recovered" for row in trace1)
    assert (tmp_path / "out" / "audit_report.md").exists()

    r2 = run_agent(goal, workdir=tmp_path, mock_llm=True)
    assert r2["recalled"] >= 1
    assert r2["steps"] < r1["steps"]


def test_compute_mosfet_power_loss_and_nan_handling(tmp_path: Path):
    records = [
        {"node_id": "N-OK", "bus_v": 24.0, "vds_peak_v": 48.0, "temp_c": 45.0, "current_a": 10.0},
        {"node_id": "N-NAN", "bus_v": float("nan"), "vds_peak_v": 50.0, "temp_c": 40.0},
        {"bad": "missing_node_id"},
    ]
    res = compute_mosfet_power_loss(tmp_path, records=records)
    assert res["ok"] is True
    assert len(res["losses"]) == 1
    assert len(res["skipped"]) == 2
    loss = res["losses"][0]
    assert loss["node_id"] == "N-OK"
    assert loss["conduction_loss_w"] == 4.4
    assert loss["switching_loss_w"] > 0
    assert loss["total_loss_w"] == round(loss["conduction_loss_w"] + loss["switching_loss_w"], 4)


def test_rank_maintenance_priority_severities(tmp_path: Path):
    records = [
        {"node_id": "N-LOW", "bus_v": 24.0, "vds_peak_v": 45.0, "temp_c": 40.0},
        {"node_id": "N-MED", "bus_v": 24.0, "vds_peak_v": 90.0, "temp_c": 50.0},
        {"node_id": "N-CRIT", "bus_v": 24.0, "vds_peak_v": 115.0, "temp_c": 95.0},
        {"node_id": "N-BROWN", "bus_v": 12.0, "vds_peak_v": 30.0, "temp_c": 50.0},
    ]
    quarantined = [{"index": 4, "node_id": "N-CORRUPT", "reason": "NaN_or_non_numeric"}]
    res = rank_maintenance_priority(tmp_path, records=records, quarantined=quarantined)
    assert res["ok"] is True
    ranking = res["ranking"]
    assert [r["node_id"] for r in ranking] == ["N-CRIT", "N-CORRUPT", "N-BROWN", "N-MED", "N-LOW"]
    assert ranking[0]["severity"] == "CRITICAL"
    assert ranking[1]["severity"] == "HIGH"
    assert ranking[2]["severity"] == "HIGH"
    assert ranking[3]["severity"] == "MEDIUM"
    assert ranking[4]["severity"] == "LOW"
