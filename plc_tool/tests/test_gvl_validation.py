import pytest
from collections.abc import Generator

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import GVLBlock, Project, Signal
from plc_tool.backend.routers import gvl


@pytest.fixture()
def client_session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    session = Session(engine)

    def override() -> Generator[Session, None, None]:
        yield session

    app = FastAPI()
    app.dependency_overrides[get_session] = override
    app.include_router(gvl.router, prefix="/api/gvl")
    yield TestClient(app), session
    session.close()


def _seed_block(session: Session) -> GVLBlock:
    p = Project(name="P1")
    session.add(p)
    session.commit()
    session.refresh(p)
    b = GVLBlock(project_id=p.id, name="GVL_IO", gvl_type="IO")
    session.add(b)
    session.commit()
    session.refresh(b)
    return b


def test_duplicate_name_create_rejected(client_session):
    client, session = client_session
    block = _seed_block(session)
    session.add(Signal(gvl_block_id=block.id, name="DI_Start", plc_data_type="BOOL", signal_type="DI"))
    session.commit()

    response = client.post(f"/api/gvl/gvl/{block.id}/signals", json={
        "name": "DI_Start", "plc_data_type": "BOOL", "signal_type": "DI"
    })
    assert response.status_code == 409
    assert "already exists" in response.json()["detail"]


def test_duplicate_name_update_rejected(client_session):
    client, session = client_session
    block = _seed_block(session)
    s1 = Signal(gvl_block_id=block.id, name="DI_A", plc_data_type="BOOL", signal_type="DI")
    s2 = Signal(gvl_block_id=block.id, name="DI_B", plc_data_type="BOOL", signal_type="DI")
    session.add(s1); session.add(s2)
    session.commit(); session.refresh(s1); session.refresh(s2)

    response = client.put(f"/api/gvl/signals/{s2.id}", json={"name": "DI_A"})
    assert response.status_code == 409
    assert "already exists" in response.json()["detail"]


def test_same_name_update_self_allowed(client_session):
    client, session = client_session
    block = _seed_block(session)
    s1 = Signal(gvl_block_id=block.id, name="DI_A", plc_data_type="BOOL", signal_type="DI")
    session.add(s1); session.commit(); session.refresh(s1)

    response = client.put(f"/api/gvl/signals/{s1.id}", json={"description": "Updated"})
    assert response.status_code == 200


def test_duplicate_name_in_batch_rejected(client_session):
    client, session = client_session
    block = _seed_block(session)

    response = client.post(f"/api/gvl/gvl/{block.id}/signals/batch", json={"signals": [
        {"name": "DI_A", "plc_data_type": "BOOL", "signal_type": "DI"},
        {"name": "DI_A", "plc_data_type": "BOOL", "signal_type": "DI"},
    ]})
    assert response.status_code == 409


def test_duplicate_address_create_rejected(client_session):
    client, session = client_session
    block = _seed_block(session)
    session.add(Signal(gvl_block_id=block.id, name="DI_A", plc_data_type="BOOL", signal_type="DI", address="%IX0.0"))
    session.commit()

    response = client.post(f"/api/gvl/gvl/{block.id}/signals", json={
        "name": "DI_B", "plc_data_type": "BOOL", "signal_type": "DI", "address": "%IX0.0"
    })
    assert response.status_code == 409
    assert "already assigned" in response.json()["detail"]


def test_empty_address_no_conflict(client_session):
    client, session = client_session
    block = _seed_block(session)
    session.add(Signal(gvl_block_id=block.id, name="DI_A", plc_data_type="BOOL", signal_type="DI", address=""))
    session.commit()

    response = client.post(f"/api/gvl/gvl/{block.id}/signals", json={
        "name": "DI_B", "plc_data_type": "BOOL", "signal_type": "DI", "address": ""
    })
    assert response.status_code == 201


def test_duplicate_address_update_rejected(client_session):
    client, session = client_session
    block = _seed_block(session)
    s1 = Signal(gvl_block_id=block.id, name="DI_A", plc_data_type="BOOL", signal_type="DI", address="%IX0.0")
    s2 = Signal(gvl_block_id=block.id, name="DI_B", plc_data_type="BOOL", signal_type="DI", address="%IX0.1")
    session.add(s1); session.add(s2)
    session.commit(); session.refresh(s1); session.refresh(s2)

    response = client.put(f"/api/gvl/signals/{s2.id}", json={"address": "%IX0.0"})
    assert response.status_code == 409


def test_invalid_identifier_rejected(client_session):
    client, session = client_session
    block = _seed_block(session)

    for invalid in ["123Start", "DI-Start", "DI Start"]:
        response = client.post(f"/api/gvl/gvl/{block.id}/signals", json={
            "name": invalid, "plc_data_type": "BOOL", "signal_type": "DI"
        })
        assert response.status_code in (422, 409), f"Expected 422/409 for '{invalid}', got {response.status_code}"


def test_valid_identifier_accepted(client_session):
    client, session = client_session
    block = _seed_block(session)

    for valid in ["DI_Start", "_Internal", "Pump01Run", "x"]:
        response = client.post(f"/api/gvl/gvl/{block.id}/signals", json={
            "name": valid, "plc_data_type": "BOOL", "signal_type": "DI"
        })
        assert response.status_code == 201, f"Expected 201 for '{valid}', got {response.status_code}"


def test_overlong_signal_name_rejected(client_session):
    client, session = client_session
    block = _seed_block(session)

    response = client.post(f"/api/gvl/gvl/{block.id}/signals", json={
        "name": "D" * 129, "plc_data_type": "BOOL", "signal_type": "DI"
    })

    assert response.status_code == 422
