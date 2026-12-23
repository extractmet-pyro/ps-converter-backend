import os, pathlib, sys, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1])); sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
os.environ["DATABASE_URL"] = "sqlite:///" + tempfile.mkdtemp() + "/test.db"; os.environ["RATE_PER_S"] = "2000"; os.environ["RATE_BURST"] = "4000"; os.environ["MAX_BATCHES_PER_SESSION"] = "50"
import pytest
from app.physics.converter import ConverterTwin
@pytest.fixture(scope="session")
def full():
    t = ConverterTwin(); t.run(20 * 3600); return t
@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c: yield c
@pytest.fixture
def auth(client):
    def f(role="engineer"): return {"Authorization": "Bearer " + client.post("/api/v1/auth/session", json=dict(role=role)).json()["data"]["token"]}
    return f
