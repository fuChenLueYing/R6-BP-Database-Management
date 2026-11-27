import re
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]


def _prometheus_counter(payload: str, name: str) -> int:
    match = re.search(rf"^{re.escape(name)} (\d+)$", payload, flags=re.MULTILINE)
    assert match, f"missing metric {name}"
    return int(match.group(1))


def test_prometheus_metrics_are_valid_and_increment(
    client: TestClient,
    guest_headers: dict[str, str],
) -> None:
    before_response = client.get("/metrics/prometheus")
    assert before_response.status_code == 200
    assert before_response.headers["content-type"].startswith("text/plain")
    before = _prometheus_counter(before_response.text, "mapbp_http_requests_total")

    assert client.get("/api/v1/capabilities").status_code == 200
    client.get("/api/v1/teams", headers=guest_headers)

    after_response = client.get("/metrics/prometheus")
    after = _prometheus_counter(after_response.text, "mapbp_http_requests_total")
    assert after >= before + 2
    assert "mapbp_http_request_duration_seconds_bucket" in after_response.text
    assert "mapbp_prediction_rows" in after_response.text
    assert "mapbp_liquipedia_external_calls_total 0" in after_response.text
    assert "path=" not in after_response.text


def test_production_topology_contains_tls_monitoring_and_internal_api() -> None:
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    services = compose["services"]
    assert {
        "db",
        "redis",
        "api",
        "web",
        "caddy",
        "prometheus",
        "alertmanager",
        "blackbox",
    } <= set(services)
    assert "ports" not in services["api"]
    assert "ports" not in services["web"]
    assert {"80:80", "443:443"} <= set(services["caddy"]["ports"])
    assert compose["networks"]["backplane"]["internal"] is True
    api_environment = services["api"]["environment"]
    assert api_environment["MAPBP_LIQUIPEDIA_API_URL"] == (
        "${MAPBP_LIQUIPEDIA_API_URL:-}"
    )
    assert api_environment["MAPBP_LIQUIPEDIA_API_KEY"] == (
        "${MAPBP_LIQUIPEDIA_API_KEY:-}"
    )
    assert api_environment["MAPBP_R6TV_MODE"] == "${MAPBP_R6TV_MODE:-manual_csv_zip}"
    assert api_environment["MAPBP_R6TV_API_URL"] == "${MAPBP_R6TV_API_URL:-}"
    assert api_environment["MAPBP_R6TV_API_KEY"] == "${MAPBP_R6TV_API_KEY:-}"
    assert services["api"]["read_only"] is True
    assert services["web"]["read_only"] is True

    caddyfile = (ROOT / "deploy" / "Caddyfile").read_text(encoding="utf-8")
    assert "reverse_proxy api:8000" in caddyfile
    assert "reverse_proxy web:8080" in caddyfile
    assert "Strict-Transport-Security" in caddyfile


def test_alert_rules_cover_availability_errors_and_latency() -> None:
    alerts = yaml.safe_load((ROOT / "monitoring" / "alerts.yml").read_text(encoding="utf-8"))
    names = {rule["alert"] for group in alerts["groups"] for rule in group["rules"]}
    assert names == {
        "MapbpApiDown",
        "MapbpReadinessProbeFailing",
        "MapbpHigh5xxRate",
        "MapbpP95LatencyHigh",
    }
    prometheus = yaml.safe_load(
        (ROOT / "monitoring" / "prometheus.yml").read_text(encoding="utf-8")
    )
    jobs = {job["job_name"] for job in prometheus["scrape_configs"]}
    assert jobs == {"mapbp-api", "mapbp-probe"}


def test_restore_and_upgrade_scripts_require_explicit_confirmation() -> None:
    restore = (ROOT / "scripts" / "b17-postgres-restore.ps1").read_text(encoding="utf-8")
    upgrade = (ROOT / "scripts" / "b17-upgrade.ps1").read_text(encoding="utf-8")
    backup = (ROOT / "scripts" / "b17-postgres-backup.ps1").read_text(encoding="utf-8")
    assert "-ConfirmRestore" in restore
    assert "pg_restore" in restore
    assert "b17-postgres-backup.ps1" in restore
    assert "-ConfirmUpgrade" in upgrade
    assert "b17-postgres-backup.ps1" in upgrade
    assert "b17-postgres-restore.ps1" in upgrade
    assert "Get-FileHash" in backup
    assert "pg_dump" in backup


def test_native_windows_deployment_assets_are_present_and_reversible() -> None:
    required = (
        "scripts/b17-native-deploy.ps1",
        "scripts/b17-native-start.ps1",
        "scripts/b17-native-stop.ps1",
        "scripts/b17-native-backup.ps1",
        "scripts/b17-native-restore.ps1",
        "scripts/b17-native-upgrade.ps1",
        "scripts/b17-native-verify.ps1",
        "scripts/open-gui.ps1",
        "Start-R6-MAPBP.cmd",
        "deploy/Caddyfile.native",
        "monitoring/prometheus.native.yml",
    )
    assert all((ROOT / relative).is_file() for relative in required)
    deploy = (ROOT / "scripts" / "b17-native-deploy.ps1").read_text(encoding="utf-8")
    restore = (ROOT / "scripts" / "b17-native-restore.ps1").read_text(encoding="utf-8")
    upgrade = (ROOT / "scripts" / "b17-native-upgrade.ps1").read_text(encoding="utf-8")
    assert "initdb.exe" in deploy
    assert "Start-NativeMonitoring" in deploy
    assert "createdb.exe" in restore
    assert "pg_restore.exe" in restore
    assert "alembic downgrade -1" in upgrade
    assert "b17-native-restore.ps1" in upgrade
    caddy = (ROOT / "deploy" / "Caddyfile.native").read_text(encoding="utf-8")
    gui = (ROOT / "scripts" / "open-gui.ps1").read_text(encoding="utf-8")
    assert "http://127.0.0.1:4176" in caddy
    assert "bind 127.0.0.1" in caddy
    assert "--app=$guiUrl" in gui
    assert "gui-edge-profile" in gui
