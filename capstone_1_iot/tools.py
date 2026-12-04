"""Capstone 1 (IoT Fleet): Four sandboxed tools that move corrupt rows to quarantine."""

from __future__ import annotations

import json
import math
from pathlib import Path
import chromadb


def list_dir(workdir: Path, directory: str = ".") -> dict:
    try:
        target = (workdir / directory).resolve()
        if workdir.resolve() not in target.parents and target != workdir.resolve():
            return {"ok": False, "error": "PermissionError", "detail": "Path outside workspace."}
        if not target.is_dir():
            return {"ok": False, "error": "FileNotFoundError", "detail": f"Missing directory '{directory}'."}
        return {"ok": True, "entries": sorted(p.name + ("/" if p.is_dir() else "") for p in target.iterdir())}
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__, "detail": str(exc)}


def read_telemetry(workdir: Path, filepath: str) -> dict:
    try:
        target = (workdir / filepath).resolve()
        if not target.is_file():
            data_dir = workdir / "data"
            hints = sorted(f"data/{p.name}" for p in data_dir.iterdir()) if data_dir.is_dir() else []
            return {"ok": False, "error": "FileNotFoundError", "detail": f"Missing '{filepath}'.", "hints": hints}
        raw = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return {"ok": False, "error": "SchemaError", "detail": "Expected JSON list of telemetry records."}
        valid, quarantined = [], []
        for idx, row in enumerate(raw):
            if not isinstance(row, dict) or "node_id" not in row:
                quarantined.append({"index": idx, "reason": "malformed_row"})
                continue
            vals = [row.get("bus_v", 0), row.get("vds_peak_v", 0), row.get("temp_c", 0)]
            if any(not isinstance(v, (int, float)) or math.isnan(float(v)) for v in vals):
                quarantined.append({"index": idx, "node_id": row.get("node_id"), "reason": "NaN_or_non_numeric"})
                continue
            valid.append(row)
        return {"ok": True, "filepath": filepath, "records": valid, "quarantined": quarantined}
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__, "detail": str(exc)}


def query_specs(workdir: Path, query_text: str) -> dict:
    try:
        client = chromadb.PersistentClient(path=str(workdir / "capstone_memory"))
        col = client.get_or_create_collection("iot_specs")
        if col.count() == 0:
            return {"ok": True, "hits": []}
        res = col.query(query_texts=[query_text], n_results=min(2, col.count()), include=["documents", "distances"])
        return {"ok": True, "hits": [{"text": d, "distance": round(float(dist), 4)} for d, dist in zip(res["documents"][0], res["distances"][0])]}
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__, "detail": str(exc)}


def write_report(workdir: Path, filepath: str, content: str) -> dict:
    try:
        target = (workdir / filepath).resolve()
        if workdir.resolve() not in target.parents and target != workdir.resolve():
            return {"ok": False, "error": "PermissionError", "detail": "Path escapes workspace."}
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return {"ok": True, "filepath": filepath, "bytes_written": len(content.encode("utf-8"))}
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__, "detail": str(exc)}


def _is_valid_number(val: object) -> bool:
    """Return True if val is a finite int or float (not bool, not NaN/inf)."""
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return False
    return math.isfinite(float(val))


def compute_mosfet_power_loss(
    workdir: Path,
    records: list[dict] | None = None,
    filepath: str = "data/fleet_telemetry.json",
    rds_on_ohm: float = 0.044,
    f_sw_hz: float = 20000.0,
    t_sw_ns: float = 60.0,
) -> dict:
    """Compute MOSFET conduction, switching, and total power loss for each valid node."""
    try:
        if records is None:
            tel = read_telemetry(workdir, filepath)
            if not tel.get("ok"):
                return tel
            records = tel["records"]

        results, skipped = [], []
        for idx, row in enumerate(records):
            if not isinstance(row, dict) or "node_id" not in row:
                skipped.append({"index": idx, "reason": "malformed_row"})
                continue
            bus_v = row.get("bus_v")
            vds_peak_v = row.get("vds_peak_v")
            temp_c = row.get("temp_c")
            if not all(_is_valid_number(v) for v in (bus_v, vds_peak_v, temp_c)):
                skipped.append({"index": idx, "node_id": row.get("node_id"), "reason": "NaN_or_invalid_numeric"})
                continue

            i_load_a = row.get("current_a")
            if not _is_valid_number(i_load_a):
                i_load_a = max(float(bus_v) / 4.0, 1.0) if float(bus_v) > 0 else 1.0
            else:
                i_load_a = float(i_load_a)

            conduction_w = round((i_load_a ** 2) * rds_on_ohm, 4)
            switching_w = round(0.5 * float(vds_peak_v) * i_load_a * (t_sw_ns * 1e-9) * f_sw_hz, 4)
            total_w = round(conduction_w + switching_w, 4)
            results.append({
                "node_id": row["node_id"],
                "i_load_a": round(i_load_a, 2),
                "conduction_loss_w": conduction_w,
                "switching_loss_w": switching_w,
                "total_loss_w": total_w,
            })
        return {"ok": True, "losses": results, "skipped": skipped}
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__, "detail": str(exc)}


def rank_maintenance_priority(
    workdir: Path,
    records: list[dict] | None = None,
    quarantined: list[dict] | None = None,
    filepath: str = "data/fleet_telemetry.json",
) -> dict:
    """Rank faulty and quarantined IoT nodes by maintenance urgency (CRITICAL, HIGH, MEDIUM, LOW)."""
    try:
        if records is None:
            tel = read_telemetry(workdir, filepath)
            if not tel.get("ok"):
                return tel
            records = tel["records"]
            if quarantined is None:
                quarantined = tel.get("quarantined", [])
        quarantined = quarantined or []

        severity_order = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1}
        ranked = []

        for row in records:
            if not isinstance(row, dict) or "node_id" not in row:
                continue
            node_id = row["node_id"]
            bus_v = row.get("bus_v")
            vds = row.get("vds_peak_v")
            temp = row.get("temp_c")
            if not all(_is_valid_number(v) for v in (bus_v, vds, temp)):
                ranked.append({
                    "node_id": node_id,
                    "severity": "HIGH",
                    "score": 80,
                    "reasons": ["NaN_or_invalid_telemetry"],
                    "recommended_action": "Inspect sensor wiring and replace/recalibrate ADC.",
                })
                continue

            reasons = []
            score = 0
            if float(vds) > 100.0:
                reasons.append(f"Vds spike ({vds}V > 100V limit)")
                score += 60
            elif float(vds) > 85.0:
                reasons.append(f"Vds ringing ({vds}V > 85V clamp)")
                score += 25
            if float(temp) > 85.0:
                reasons.append(f"Thermal fault ({temp}C > 85C limit)")
                score += 40
            elif float(temp) > 70.0:
                reasons.append(f"Elevated temperature ({temp}C > 70C)")
                score += 20
            if float(bus_v) < 18.0:
                reasons.append(f"Bus brownout ({bus_v}V < 18V)")
                score += 35

            if score >= 60:
                severity = "CRITICAL"
                action = "Immediate shutdown; inspect MOSFET/TVS clamp and thermal dissipation."
            elif score >= 35:
                severity = "HIGH"
                action = "Schedule urgent maintenance; check power supply and cooling."
            elif score >= 20:
                severity = "MEDIUM"
                action = "Monitor closely and inspect during next maintenance window."
            else:
                severity = "LOW"
                action = "Normal operation; no immediate action required."

            ranked.append({
                "node_id": node_id,
                "severity": severity,
                "score": score,
                "reasons": reasons or ["Within nominal limits"],
                "recommended_action": action,
            })

        for q in quarantined:
            q_id = q.get("node_id") or f"ROW-{q.get('index', '?')}"
            ranked.append({
                "node_id": q_id,
                "severity": "HIGH",
                "score": 75,
                "reasons": [f"Quarantined: {q.get('reason', 'corrupt_data')}"],
                "recommended_action": "Quarantine node; verify telemetry payload and sensor health.",
            })

        ranked.sort(key=lambda item: (severity_order.get(item["severity"], 0), item["score"]), reverse=True)
        return {"ok": True, "ranking": ranked}
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__, "detail": str(exc)}


TOOL_REGISTRY = {
    "list_dir": list_dir,
    "read_telemetry": read_telemetry,
    "query_specs": query_specs,
    "compute_mosfet_power_loss": compute_mosfet_power_loss,
    "rank_maintenance_priority": rank_maintenance_priority,
    "write_report": write_report,
}
