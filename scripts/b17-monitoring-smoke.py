from __future__ import annotations

import argparse
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import httpx
import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROMTOOL = ROOT / ".tools" / "prometheus-2.55.1" / "promtool.exe"
DEFAULT_OUTPUT = ROOT / "artifacts" / "acceptance" / "B17" / "monitoring.json"


def _run(command: list[str]) -> str:
    result = subprocess.run(
        command,
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"command failed ({result.returncode}): {' '.join(command)}\n"
            f"{result.stdout}\n{result.stderr}"
        )
    return "\n".join(part for part in (result.stdout, result.stderr) if part.strip())


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate B17 metrics and alert rules.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8002")
    parser.add_argument("--promtool", type=Path, default=DEFAULT_PROMTOOL)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    if not args.promtool.exists():
        raise FileNotFoundError(f"promtool not found: {args.promtool}")
    prometheus = yaml.safe_load(
        (ROOT / "monitoring" / "prometheus.yml").read_text(encoding="utf-8")
    )
    alerts = yaml.safe_load((ROOT / "monitoring" / "alerts.yml").read_text(encoding="utf-8"))

    config_check = _run(
        [str(args.promtool), "check", "config", str(ROOT / "monitoring" / "prometheus.yml")]
    )
    rules_check = _run(
        [str(args.promtool), "check", "rules", str(ROOT / "monitoring" / "alerts.yml")]
    )
    trigger_check = _run(
        [str(args.promtool), "test", "rules", str(ROOT / "monitoring" / "alerts.test.yml")]
    )

    health = httpx.get(f"{args.base_url}/healthz", timeout=10)
    ready = httpx.get(f"{args.base_url}/readyz", timeout=10)
    metrics = httpx.get(f"{args.base_url}/metrics/prometheus", timeout=10)
    health.raise_for_status()
    ready.raise_for_status()
    metrics.raise_for_status()
    required_metrics = (
        "mapbp_http_requests_total",
        "mapbp_http_responses_total",
        "mapbp_http_request_duration_seconds_bucket",
        "mapbp_prediction_rows",
    )
    missing = [name for name in required_metrics if name not in metrics.text]
    if missing:
        raise RuntimeError(f"missing Prometheus metrics: {missing}")

    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "base_url": args.base_url,
        "health_status": health.status_code,
        "ready_status": ready.status_code,
        "metrics_status": metrics.status_code,
        "metrics_content_type": metrics.headers.get("content-type"),
        "metric_families": required_metrics,
        "scrape_jobs": [job["job_name"] for job in prometheus["scrape_configs"]],
        "alert_rules": [
            rule["alert"] for group in alerts["groups"] for rule in group["rules"]
        ],
        "promtool_config": config_check,
        "promtool_rules": rules_check,
        "promtool_trigger_test": trigger_check,
        "alert_trigger_verified": "SUCCESS" in trigger_check,
        "passed": True,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
