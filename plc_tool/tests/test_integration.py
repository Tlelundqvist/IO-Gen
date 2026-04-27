"""Integration tests: full user workflows across multiple routers, shared in-memory DB."""
from collections.abc import Generator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from plc_tool.backend.database import get_session
from plc_tool.backend.routers import generate, gvl, hardware, projects, reports


@pytest.fixture()
def client_session():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    session = Session(engine)

    def override() -> Generator[Session, None, None]:
        yield session

    app = FastAPI()
    app.dependency_overrides[get_session] = override
    app.include_router(projects.router, prefix="/api/projects")
    app.include_router(gvl.router, prefix="/api/gvl")
    app.include_router(generate.router, prefix="/api")
    app.include_router(reports.router, prefix="/api/reports")
    app.include_router(hardware.router, prefix="/api/hardware")
    yield TestClient(app), session
    session.close()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _create_project(client, name="TestProject"):
    r = client.post("/api/projects/", json={"name": name, "notes": ""})
    assert r.status_code == 201
    return r.json()["id"]


def _create_block(client, project_id, name="GVL_IO", gvl_type="IO"):
    r = client.post(
        f"/api/gvl/projects/{project_id}/gvl",
        json={"name": name, "gvl_type": gvl_type, "notes": ""},
    )
    assert r.status_code == 201
    return r.json()["id"]


def _create_signal(client, block_id, name, signal_type="DI", plc_data_type="BOOL"):
    r = client.post(
        f"/api/gvl/gvl/{block_id}/signals",
        json={"name": name, "signal_type": signal_type, "plc_data_type": plc_data_type},
    )
    assert r.status_code == 201
    return r.json()["id"]


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_full_project_workflow(client_session):
    client, _ = client_session

    project_id = _create_project(client, "WorkflowProject")
    block_id = _create_block(client, project_id, "GVL_MAIN", "IO")
    _create_signal(client, block_id, "DI_PumpStart")
    _create_signal(client, block_id, "DO_ValveOpen", signal_type="DO")

    r = client.post(f"/api/projects/{project_id}/gvl")
    assert r.status_code == 200
    data = r.json()
    assert data["project_id"] == project_id
    codes = [b["code"] for b in data["blocks"]]
    combined = "\n".join(codes)
    assert "DI_PumpStart" in combined
    assert "DO_ValveOpen" in combined
    assert "VAR_GLOBAL" in combined
    assert "END_VAR" in combined


def test_codesys_xml_contains_signals(client_session):
    client, _ = client_session

    project_id = _create_project(client, "XMLProject")
    block_id = _create_block(client, project_id, "GVL_IO", "IO")
    _create_signal(client, block_id, "DI_Sensor1")
    _create_signal(client, block_id, "AI_Pressure", signal_type="AI", plc_data_type="REAL")

    r = client.get(f"/api/gvl/{block_id}/codesys-xml")
    assert r.status_code == 200
    assert "application/xml" in r.headers["content-type"]
    body = r.text
    assert "<![CDATA[" in body
    assert "DI_Sensor1" in body
    assert "AI_Pressure" in body
    assert "VAR_GLOBAL" in body


def test_csv_report_contains_signals(client_session):
    client, _ = client_session

    project_id = _create_project(client, "CSVProject")
    block_id = _create_block(client, project_id, "GVL_IO", "IO")
    _create_signal(client, block_id, "DI_LevelHigh")
    _create_signal(client, block_id, "DO_AlarmBell", signal_type="DO")

    r = client.get(f"/api/reports/projects/{project_id}/export-csv")
    assert r.status_code == 200
    assert "text/csv" in r.headers["content-type"]
    body = r.text
    assert "DI_LevelHigh" in body
    assert "DO_AlarmBell" in body


def test_hardware_card_assignment_flow(client_session):
    client, _ = client_session

    project_id = _create_project(client, "HWProject")
    block_id = _create_block(client, project_id, "GVL_IO", "IO")
    signal_id = _create_signal(client, block_id, "DI_MotorRun", signal_type="DI")

    r = client.post(
        f"/api/hardware/gvl/{block_id}/cards",
        json={
            "card_type": "750-430",
            "signal_type": "DI",
            "channel_count": 8,
            "rack": 0,
            "slot": 1,
        },
    )
    assert r.status_code == 201
    card_id = r.json()["id"]

    r = client.post(
        f"/api/hardware/cards/{card_id}/assignments",
        json={"signal_id": signal_id, "channel_index": 0},
    )
    assert r.status_code == 201

    r = client.get(f"/api/hardware/gvl/{block_id}/assignments")
    assert r.status_code == 200
    assignments = r.json()
    assert len(assignments) == 1
    assert assignments[0]["signal_id"] == signal_id
    assert assignments[0]["channel_index"] == 0
    assert assignments[0]["card_id"] == card_id


def test_delete_project_cascades(client_session):
    client, _ = client_session

    project_id = _create_project(client, "DeleteProject")
    block_id = _create_block(client, project_id, "GVL_IO", "IO")
    _create_signal(client, block_id, "DI_Start")
    _create_signal(client, block_id, "DO_Stop", signal_type="DO")

    r = client.delete(f"/api/projects/{project_id}")
    assert r.status_code == 204

    # Block no longer exists — list_signals returns 404
    r = client.get(f"/api/gvl/gvl/{block_id}/signals")
    assert r.status_code == 404


def test_project_history_tracks_signal_update(client_session):
    client, _ = client_session

    project_id = _create_project(client, "HistoryProject")
    block_id = _create_block(client, project_id, "GVL_IO", "IO")
    signal_id = _create_signal(client, block_id, "DI_Start")

    updated = client.put(
        f"/api/gvl/signals/{signal_id}",
        json={"description": "Updated from history test"},
    )
    assert updated.status_code == 200

    history = client.get(f"/api/projects/{project_id}/history")

    assert history.status_code == 200
    entries = history.json()
    assert len(entries) >= 2
    assert entries[0]["entity_type"] == "signal"
    assert entries[0]["action"] == "update"
    assert entries[0]["entity_id"] == signal_id
    assert entries[0]["before_json"]["description"] == ""
    assert entries[0]["after_json"]["description"] == "Updated from history test"
