import pytest
pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi import FastAPI
from fastapi.testclient import TestClient

from verifier_routes import router

app = FastAPI()
app.include_router(router)


def test_check_step_route():
    r = TestClient(app).post("/api/check_step", json={"problem_id": "p1", "previous": "5x - 7 = 2x + 8", "current": "x = 5"})
    assert r.status_code == 200
    assert r.json() == {"equivalent": True, "final_answer_reached": True, "error_type": None}
