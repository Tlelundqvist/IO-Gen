from fastapi.testclient import TestClient

from plc_tool.backend.main import app


def test_favicon_does_not_404():
    response = TestClient(app).get("/favicon.ico")

    assert response.status_code == 204
