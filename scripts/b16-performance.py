from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import socket
import statistics
import subprocess
import sys
import time
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
PYTHON = BACKEND / ".venv" / "Scripts" / "python.exe"
DEFAULT_DATABASE = BACKEND / ".e2e-data" / "mapbp-e2e.db"
DEFAULT_OUTPUT = ROOT / "artifacts" / "acceptance" / "B16" / "performance.json"


def _percentile(values: Iterable[float], fraction: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = max(0, min(len(ordered) - 1, int(len(ordered) * fraction) - 1))
    return ordered[index]


def _wait_for_port(port: int, process: subprocess.Popen[str], timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            stdout, stderr = process.communicate(timeout=2)
            raise RuntimeError(f"backend exited early\nstdout={stdout}\nstderr={stderr}")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.25):
                return
        except OSError:
            time.sleep(0.15)
    raise TimeoutError(f"backend did not listen on port {port}")


async def _login(client: httpx.AsyncClient, base_url: str) -> dict[str, str]:
    response = await client.post(
        f"{base_url}/api/v1/auth/login",
        json={"username": "analyst", "password": "Analyst!2026"},
    )
    response.raise_for_status()
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def _prepare_payloads(
    client: httpx.AsyncClient,
    base_url: str,
    headers: dict[str, str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    matches = (await client.get(f"{base_url}/api/v1/matches", headers=headers)).json()
    snapshots = (await client.get(f"{base_url}/api/v1/snapshots", headers=headers)).json()
    map_pools = (await client.get(f"{base_url}/api/v1/map-pools", headers=headers)).json()
    if not matches or not snapshots or not map_pools:
        raise RuntimeError("performance fixture requires matches, snapshots, and map pools")
    match = matches[0]
    snapshot = next(
        row for row in snapshots if row["id"] == match["data_snapshot_id"] and row["status"] == "verified"
    )
    map_id = map_pools[0]["maps"][0]
    map_payload = {
        "match_id": match["id"],
        "data_snapshot_id": snapshot["id"],
        "acting_team_id": match["team_b_id"],
        "target_team_id": match["team_a_id"],
        "rules_version": match["rules_version"],
        "map_id": map_id,
        "side": "attack",
        "prediction_stage": "pre_match",
        "scenario": "baseline",
    }
    simulation_payload = {
        "team_a_map_probability": 0.57,
        "team_b_map_probability": 0.43,
        "best_of": match["best_of"],
        "simulations": 2000,
        "seed": 42017,
    }
    return map_payload, simulation_payload


async def _timed_post(
    client: httpx.AsyncClient,
    url: str,
    *,
    headers: dict[str, str],
    payload: dict[str, Any],
) -> tuple[float, int]:
    started = time.perf_counter()
    try:
        response = await client.post(url, headers=headers, json=payload)
        status = response.status_code
    except httpx.HTTPError:
        status = 599
    elapsed_ms = (time.perf_counter() - started) * 1000
    return elapsed_ms, status


async def _run_load(
    client: httpx.AsyncClient,
    *,
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    samples: int,
    concurrency: int,
) -> tuple[list[float], list[int]]:
    semaphore = asyncio.Semaphore(concurrency)

    async def one() -> tuple[float, int]:
        async with semaphore:
            return await _timed_post(client, url, headers=headers, payload=payload)

    results = await asyncio.gather(*(one() for _ in range(samples)))
    return [elapsed for elapsed, _ in results], [status for _, status in results]


async def run(args: argparse.Namespace) -> dict[str, Any]:
    args.database = args.database.resolve()
    args.output = args.output.resolve()
    if not args.database.exists():
        raise FileNotFoundError(
            f"{args.database} is missing; run scripts/test-e2e.ps1 before the B16 performance test"
        )
    env = {
        **os.environ,
        "MAPBP_ENVIRONMENT": "test",
        "MAPBP_DATABASE_URL": f"sqlite:///{args.database.as_posix()}",
        "MAPBP_ARTIFACTS_DIR": str(ROOT / "artifacts" / "e2e" / "models"),
        "MAPBP_SEED_DEMO_DATA": "false",
        "MAPBP_AUTO_CREATE_SCHEMA": "false",
        "MAPBP_LIQUIPEDIA_MODE": "manual_only",
        "MAPBP_LIQUIPEDIA_API_URL": "",
        "MAPBP_LIQUIPEDIA_API_KEY": "",
        "PYTHONPATH": str(BACKEND),
    }
    process = subprocess.Popen(
        [
            str(PYTHON),
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(args.port),
        ],
        cwd=BACKEND,
        env=env,
        text=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
    )
    try:
        _wait_for_port(args.port, process)
        base_url = f"http://127.0.0.1:{args.port}"
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                if httpx.get(f"{base_url}/healthz", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.2)
        else:
            raise TimeoutError("backend health endpoint did not become ready")
        timeout = httpx.Timeout(60.0, connect=10.0)
        limits = httpx.Limits(max_connections=args.concurrency + 2, max_keepalive_connections=0)
        async with httpx.AsyncClient(timeout=timeout, limits=limits) as client:
            headers = await _login(client, base_url)
            map_payload, simulation_payload = await _prepare_payloads(client, base_url, headers)
            simulation_url = f"{base_url}/api/v1/predictions/simulate"
            map_url = f"{base_url}/api/v1/predictions/map"

            for _ in range(max(1, args.warmup)):
                await client.post(simulation_url, headers=headers, json=simulation_payload)

            single_samples, single_statuses = await _run_load(
                client,
                url=simulation_url,
                headers=headers,
                payload=simulation_payload,
                samples=args.single_samples,
                concurrency=1,
            )
            concurrent_samples, concurrent_statuses = await _run_load(
                client,
                url=simulation_url,
                headers=headers,
                payload=simulation_payload,
                samples=args.concurrent_samples,
                concurrency=args.concurrency,
            )
            map_samples: list[float] = []
            map_statuses: list[int] = []
            for scenario in ("baseline", "optimistic", "pessimistic"):
                payload = {**map_payload, "scenario": scenario}
                elapsed, status = await _timed_post(
                    client,
                    map_url,
                    headers=headers,
                    payload=payload,
                )
                map_samples.append(elapsed)
                map_statuses.append(status)

        report = {
            "generated_at": datetime.now(UTC).isoformat(),
            "environment": {
                "base_url": base_url,
                "database": str(args.database),
                "workers": 1,
                "platform": platform.platform(),
                "machine": platform.machine(),
                "processor": platform.processor(),
                "cpu_count": os.cpu_count(),
                "python": sys.version,
            },
            "target_ms": 5000,
            "series_simulation": {
                "iterations": len(single_samples),
                "failures": sum(status != 200 for status in single_statuses),
                "p50_ms": round(statistics.median(single_samples), 3),
                "p95_ms": round(_percentile(single_samples, 0.95), 3),
                "max_ms": round(max(single_samples), 3),
            },
            "concurrent_load": {
                "iterations": len(concurrent_samples),
                "concurrency": args.concurrency,
                "failures": sum(status != 200 for status in concurrent_statuses),
                "p50_ms": round(statistics.median(concurrent_samples), 3),
                "p95_ms": round(_percentile(concurrent_samples, 0.95), 3),
                "max_ms": round(max(concurrent_samples), 3),
            },
            "map_prediction_write": {
                "iterations": len(map_samples),
                "failures": sum(status != 201 for status in map_statuses),
                "p95_ms": round(_percentile(map_samples, 0.95), 3),
                "max_ms": round(max(map_samples), 3),
            },
        }
        report["passed"] = (
            report["series_simulation"]["p95_ms"] < report["target_ms"]
            and report["concurrent_load"]["p95_ms"] < report["target_ms"]
            and report["series_simulation"]["failures"] == 0
            and report["concurrent_load"]["failures"] == 0
            and report["map_prediction_write"]["failures"] == 0
        )
        if not report["passed"]:
            raise RuntimeError(json.dumps(report, ensure_ascii=False, indent=2))
        return report
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the B16 API latency and load gate.")
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--port", type=int, default=8011)
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--single-samples", type=int, default=40)
    parser.add_argument("--concurrent-samples", type=int, default=60)
    parser.add_argument("--concurrency", type=int, default=12)
    args = parser.parse_args()
    report = asyncio.run(run(args))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
