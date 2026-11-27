import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_ROOT = Path(tempfile.mkdtemp(prefix="mapbp-backend-tests-"))
os.environ["MAPBP_ENVIRONMENT"] = "test"
os.environ["MAPBP_DATABASE_URL"] = f"sqlite:///{(TEST_ROOT / 'test.db').as_posix()}"
os.environ["MAPBP_JWT_SECRET"] = "test-only-secret-that-is-at-least-32-bytes"
os.environ["MAPBP_SEED_DEMO_DATA"] = "true"
os.environ["MAPBP_AUTO_CREATE_SCHEMA"] = "true"
os.environ["MAPBP_ARTIFACTS_DIR"] = str(TEST_ROOT / "artifacts")
os.environ["MAPBP_LIQUIPEDIA_MODE"] = "manual_only"
os.environ["MAPBP_LIQUIPEDIA_API_URL"] = ""
os.environ["MAPBP_LIQUIPEDIA_API_KEY"] = ""
os.environ["MAPBP_R6TV_MODE"] = "manual_csv_zip"
os.environ["MAPBP_R6TV_API_URL"] = ""
os.environ["MAPBP_R6TV_API_KEY"] = ""

from app.main import app  # noqa: E402

ROOT_BOOTSTRAP_PASSWORD = "RootFirstUse!2026"


@pytest.fixture(scope="session")
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


def _token(client: TestClient, username: str, password: str) -> str:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


@pytest.fixture(scope="session")
def analyst_headers(client: TestClient) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(client, 'analyst', 'Analyst!2026')}"}


@pytest.fixture(scope="session")
def root_headers(client: TestClient) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(client, 'root', ROOT_BOOTSTRAP_PASSWORD)}"}


@pytest.fixture(scope="session")
def second_analyst_headers(client: TestClient) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(client, 'zhouning', 'Analyst2!2026')}"}


@pytest.fixture(scope="session")
def guest_headers(client: TestClient) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(client, 'guest', 'Guest!2026')}"}
