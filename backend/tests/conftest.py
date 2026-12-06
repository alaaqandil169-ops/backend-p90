import os
import sys
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["UPLOAD_DIR"] = f"{_tmp}/uploads"
os.environ["SEED_DEMO_DATA"] = "true"
os.environ["EMBEDDING_BACKEND"] = "lexical"
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.security import reset_rate_limits


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:  # runs lifespan → creates tables + seeds the demo data
        yield c


@pytest.fixture(autouse=True)
def _reset_limits():
    reset_rate_limits()


def login(client, email, password):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def student(client):
    return login(client, "ahmed@student.test", "Student@1234")


@pytest.fixture(scope="module")
def provider(client):
    return login(client, "chevening@provider.test", "Provider@1234")


@pytest.fixture(scope="module")
def admin(client):
    return login(client, "admin@smart.test", "Admin@1234")
