from collections.abc import Generator

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import GVLBlock, Project, Signal
from plc_tool.backend.routers import generate, gvl, hardware, projects


def make_client() -> tuple[TestClient, Session]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    session = Session(engine)

    def override_session() -> Generator[Session, None, None]:
        yield session

    app = FastAPI()
    app.dependency_overrides[get_session] = override_session
    app.include_router(projects.router, prefix="/api/projects")
    app.include_router(gvl.router, prefix="/api/gvl")
    app.include_router(hardware.router, prefix="/api/hardware")
    app.include_router(generate.router, prefix="/api")
    return TestClient(app), session


def test_project_process_image_settings_can_be_updated():
    client, _ = make_client()
    created = client.post("/api/projects", json={"name": "P1", "notes": ""})
    project_id = created.json()["id"]

    updated = client.put(
        f"/api/projects/{project_id}",
        json={
            "input_process_start_byte": 2,
            "output_process_start_byte": 4,
            "align_input_word_boundary": True,
            "align_output_word_boundary": True,
        },
    )

    assert updated.status_code == 200
    body = updated.json()
    assert body["input_process_start_byte"] == 2
    assert body["output_process_start_byte"] == 4
    assert body["align_input_word_boundary"] is True
    assert body["align_output_word_boundary"] is True


def test_project_process_image_update_recalculates_unlocked_addresses():
    client, session = make_client()
    project = Project(name="P1")
    session.add(project)
    session.commit()
    session.refresh(project)
    block = GVLBlock(project_id=project.id, name="GVL_IO", gvl_type="IO")
    session.add(block)
    session.commit()
    session.refresh(block)
    signal = Signal(gvl_block_id=block.id, name="Level", plc_data_type="INT", signal_type="AI")
    session.add(signal)
    session.commit()
    session.refresh(signal)

    card = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-457", "channel_count": 4, "signal_type": "AI"},
    ).json()
    assigned = client.post(
        f"/api/hardware/cards/{card['id']}/assignments",
        json={"channel_index": 1, "signal_id": signal.id},
    )
    assert assigned.status_code == 201
    assert assigned.json()["derived_address"] == "%IW2"

    updated = client.put(
        f"/api/projects/{project.id}",
        json={"input_process_start_byte": 6},
    )

    assert updated.status_code == 200
    session.refresh(signal)
    assert signal.address == "%IW4"


def test_project_name_too_long_is_rejected():
    client, _ = make_client()

    response = client.post("/api/projects", json={"name": "P" * 121, "notes": ""})

    assert response.status_code == 422
