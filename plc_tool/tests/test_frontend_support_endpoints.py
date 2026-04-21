from collections.abc import Generator

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import GVLBlock, Project, Signal
from plc_tool.backend.routers.generate import router as generate_router
from plc_tool.backend.routers.gvl import router as gvl_router
from plc_tool.backend.routers.reports import router as reports_router


def make_client() -> tuple[TestClient, Session]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    session = Session(engine)

    def override_session() -> Generator[Session, None, None]:
        yield session

    app = FastAPI()
    app.dependency_overrides[get_session] = override_session
    app.include_router(gvl_router, prefix="/api/gvl")
    app.include_router(generate_router, prefix="/api")
    app.include_router(reports_router, prefix="/api/reports")
    return TestClient(app), session


def seed_gvl(session: Session) -> GVLBlock:
    project = Project(name="P1")
    session.add(project)
    session.commit()
    session.refresh(project)
    block = GVLBlock(project_id=project.id, name="GVL_IO", gvl_type="IO")
    session.add(block)
    session.commit()
    session.refresh(block)
    return block


def test_parse_st_endpoint_returns_parsed_signals():
    client, _ = make_client()

    response = client.post("/api/gvl/parse-st", json={"text": "Valve AT %QX0.0 : BOOL; // NO"})

    assert response.status_code == 200
    assert response.json()[0]["name"] == "Valve"
    assert response.json()[0]["signal_type"] == "DO"


def test_signal_endpoint_preserves_import_metadata_fields():
    client, session = make_client()
    block = seed_gvl(session)

    created = client.post(
        f"/api/gvl/gvl/{block.id}/signals",
        json={
            "name": "Level",
            "system": "SYS",
            "component_identifier": "P101",
            "plc_identifier": "PLC1",
            "io_card_identifier": "R0S2",
            "channel_on_card": "3",
            "card_type": "750-467",
            "alarm_signal_identifier": "LAH",
            "global_variable_list_name": "GVL_IO",
            "plc_data_type": "INT",
            "signal_type": "AI",
        },
    )

    assert created.status_code == 201
    body = created.json()
    assert body["system"] == "SYS"
    assert body["component_identifier"] == "P101"
    assert body["io_card_identifier"] == "R0S2"
    assert body["channel_on_card"] == "3"


def test_project_signal_endpoint_lists_and_moves_between_gvls():
    client, session = make_client()
    block_a = seed_gvl(session)
    block_b = GVLBlock(project_id=block_a.project_id, name="GVL_AO", gvl_type="IO")
    session.add(block_b)
    session.commit()
    session.refresh(block_b)
    signal = Signal(gvl_block_id=block_a.id, name="Valve", plc_data_type="BOOL", signal_type="DO")
    session.add(signal)
    session.commit()
    session.refresh(signal)

    listed = client.get(f"/api/gvl/projects/{block_a.project_id}/signals")
    assert listed.status_code == 200
    assert [row["name"] for row in listed.json()] == ["Valve"]

    moved = client.put(f"/api/gvl/signals/{signal.id}", json={"gvl_block_id": block_b.id})
    assert moved.status_code == 200
    assert moved.json()["gvl_block_id"] == block_b.id


def test_generate_gvl_endpoint_returns_text_for_block():
    client, session = make_client()
    block = seed_gvl(session)
    session.add(Signal(gvl_block_id=block.id, name="Valve", plc_data_type="BOOL", signal_type="DO", address="%QX0.0"))
    session.commit()

    response = client.post(f"/api/generate/gvl/{block.id}")

    assert response.status_code == 200
    assert "Valve AT %QX0.0 : BOOL;" in response.json()["code"]


def test_io_test_protocol_endpoint_returns_excel_response():
    client, session = make_client()
    block = seed_gvl(session)

    response = client.get(f"/api/reports/gvl/{block.id}/io-test")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument")
