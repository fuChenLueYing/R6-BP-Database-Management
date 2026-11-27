from __future__ import annotations

import argparse
import hashlib
import json
import os
import socket
import sqlite3
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
PYTHON = BACKEND / ".venv" / "Scripts" / "python.exe"
DEFAULT_SOURCE = BACKEND / ".e2e-data" / "mapbp-e2e.db"
DEFAULT_OUTPUT_DIR = ROOT / "artifacts" / "acceptance" / "B16" / "recovery"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _table_state(path: Path) -> tuple[list[str], dict[str, int]]:
    connection = sqlite3.connect(path)
    try:
        tables = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        counts = {
            table: int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
            for table in tables
        }
    finally:
        connection.close()
    return tables, counts


def _backup(source: Path, restored: Path) -> None:
    restored.parent.mkdir(parents=True, exist_ok=True)
    for candidate in (
        restored,
        restored.with_name(f"{restored.name}-wal"),
        restored.with_name(f"{restored.name}-shm"),
        restored.with_name(f"{restored.name}-journal"),
    ):
        candidate.unlink(missing_ok=True)
    source_db = sqlite3.connect(source)
    restored_db = sqlite3.connect(restored)
    try:
        source_db.backup(restored_db)
    finally:
        restored_db.close()
        source_db.close()


def _wait_for_port(port: int, process: subprocess.Popen[str], timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            output = process.stdout.read() if process.stdout else ""
            raise RuntimeError(f"restored backend exited early: {output}")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.25):
                return
        except OSError:
            time.sleep(0.15)
    raise TimeoutError(f"restored backend did not listen on {port}")


def run(args: argparse.Namespace) -> dict[str, Any]:
    args.source = args.source.resolve()
    args.output_dir = args.output_dir.resolve()
    if not args.source.exists():
        raise FileNotFoundError(
            f"{args.source} is missing; run scripts/test-e2e.ps1 before the B16 recovery drill"
        )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    restored = args.output_dir / "restored-mapbp.db"
    _backup(args.source, restored)
    source_tables, source_counts = _table_state(args.source)
    restored_tables, restored_counts = _table_state(restored)
    connection = sqlite3.connect(restored)
    try:
        integrity_rows = connection.execute("PRAGMA integrity_check").fetchall()
        foreign_key_rows = connection.execute("PRAGMA foreign_key_check").fetchall()
        alembic_version = connection.execute("SELECT version_num FROM alembic_version").fetchone()
    finally:
        connection.close()
    integrity_ok = integrity_rows == [("ok",)]
    foreign_keys_ok = foreign_key_rows == []
    counts_match = source_counts == restored_counts and source_tables == restored_tables

    env = {
        **os.environ,
        "MAPBP_ENVIRONMENT": "test",
        "MAPBP_DATABASE_URL": f"sqlite:///{restored.as_posix()}",
        "MAPBP_ARTIFACTS_DIR": str(ROOT / "artifacts" / "e2e" / "models"),
        "MAPBP_SEED_DEMO_DATA": "false",
        "MAPBP_AUTO_CREATE_SCHEMA": "false",
        "MAPBP_LIQUIPEDIA_MODE": "manual_only",
        "MAPBP_LIQUIPEDIA_API_URL": "",
        "MAPBP_LIQUIPEDIA_API_KEY": "",
        "PYTHONPATH": str(BACKEND),
    }
    log_path = args.output_dir / "restored-uvicorn.log"
    log_file = log_path.open("w", encoding="utf-8")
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
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )
    api_probe: dict[str, Any] = {}
    try:
        _wait_for_port(args.port, process)
        base_url = f"http://127.0.0.1:{args.port}"
        last_ready: httpx.Response | None = None
        last_error = ""
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError(f"restored backend exited early; see {log_path}")
            try:
                ready = httpx.get(f"{base_url}/readyz", timeout=2)
                if ready.status_code == 200:
                    break
                last_ready = ready
                time.sleep(0.2)
            except httpx.HTTPError as exc:
                last_error = str(exc)
                time.sleep(0.2)
        else:
            detail = (
                f"status={last_ready.status_code} body={last_ready.text}"
                if last_ready is not None
                else last_error
            )
            raise TimeoutError(f"restored backend readiness probe timed out: {detail}")
        login = httpx.post(
            f"{base_url}/api/v1/auth/login",
            json={"username": "analyst", "password": "Analyst!2026"},
            timeout=10,
        )
        login.raise_for_status()
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        teams = httpx.get(f"{base_url}/api/v1/teams", headers=headers, timeout=10)
        matches = httpx.get(f"{base_url}/api/v1/matches", headers=headers, timeout=10)
        teams.raise_for_status()
        matches.raise_for_status()
        api_probe = {
            "ready_status": ready.status_code,
            "ready_body": ready.json(),
            "login_status": login.status_code,
            "teams_status": teams.status_code,
            "team_count": len(teams.json()),
            "matches_status": matches.status_code,
            "match_count": len(matches.json()),
        }
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        log_file.close()

    api_ok = (
        api_probe.get("ready_status") == 200
        and api_probe.get("ready_body", {}).get("database") == "ok"
        and api_probe.get("login_status") == 200
        and api_probe.get("teams_status") == 200
        and api_probe.get("team_count", 0) > 0
        and api_probe.get("matches_status") == 200
        and api_probe.get("match_count", 0) > 0
    )
    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "source": str(args.source),
        "restored": str(restored),
        "source_sha256": _sha256(args.source),
        "restored_sha256": _sha256(restored),
        "table_count": len(restored_tables),
        "row_counts": restored_counts,
        "alembic_version": alembic_version[0] if alembic_version else None,
        "integrity_check": integrity_rows,
        "foreign_key_violations": foreign_key_rows,
        "integrity_ok": integrity_ok,
        "foreign_keys_ok": foreign_keys_ok,
        "row_counts_match": counts_match,
        "api_probe": api_probe,
        "api_probe_ok": api_ok,
    }
    report["passed"] = integrity_ok and foreign_keys_ok and counts_match and api_ok
    if not report["passed"]:
        raise RuntimeError(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the B16 SQLite backup and restore drill.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--port", type=int, default=8012)
    args = parser.parse_args()
    report = run(args)
    output = args.output_dir / "recovery.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
