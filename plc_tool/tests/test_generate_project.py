from collections.abc import Generator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import GVLBlock, Project, Signal
from plc_tool.backend.routers import generate, gvl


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
    app.include_router(generate.router, prefix="/api")
    client = TestClient(app)
    yield client, session
    session.close()


def test_generate_project_gvl_returns_all_blocks(client_session):
    client, session = client_session
    project = Project(name="P1")
    session.add(project)
    session.commit()
    session.refresh(project)
    b1 = GVLBlock(project_id=project.id, name="GVL_IO", gvl_type="IO")
    b2 = GVLBlock(project_id=project.id, name="GVL_COM", gvl_type="IO")
    session.add(b1); session.add(b2)
    session.commit(); session.refresh(b1); session.refresh(b2)
    session.add(Signal(gvl_block_id=b1.id, name="DI_Start", plc_data_type="BOOL", signal_type="DI"))
    session.add(Signal(gvl_block_id=b2.id, name="COM_Ready", plc_data_type="BOOL", signal_type="INTERNAL"))
    session.commit()

    response = client.post(f"/api/projects/{project.id}/gvl")
    assert response.status_code == 200
    data = response.json()
    assert "blocks" in data
    assert len(data["blocks"]) == 2
    assert data["project_id"] == project.id
    names = [b["name"] for b in data["blocks"]]
    assert "GVL_IO" in names
    assert "GVL_COM" in names
    codes = [b["code"] for b in data["blocks"]]
    assert all("VAR_GLOBAL" in c for c in codes)
    assert all("END_VAR" in c for c in codes)
    assert any("DI_Start" in c for c in codes)
    assert any("COM_Ready" in c for c in codes)


def test_generate_project_gvl_empty_project(client_session):
    client, session = client_session
    project = Project(name="Empty")
    session.add(project)
    session.commit()
    session.refresh(project)

    response = client.post(f"/api/projects/{project.id}/gvl")
    assert response.status_code == 200
    assert response.json()["blocks"] == []


def test_generate_project_gvl_404_unknown_project(client_session):
    client, session = client_session

    response = client.post("/api/projects/9999/gvl")
    assert response.status_code == 404


def test_export_codesys_xml_structure(client_session):
    client, session = client_session
    project = Project(name="P1")
    session.add(project)
    session.commit()
    session.refresh(project)
    block = GVLBlock(project_id=project.id, name="GVL_IO", gvl_type="IO")
    session.add(block)
    session.commit()
    session.refresh(block)
    session.add(Signal(gvl_block_id=block.id, name="DI_Start", plc_data_type="BOOL", signal_type="DI"))
    session.commit()

    response = client.get(f"/api/gvl/{block.id}/codesys-xml")
    assert response.status_code == 200
    assert "application/xml" in response.headers["content-type"]
    body = response.text
    assert 'xmlns="http://www.3s-software.com/schemas/CoDeSys-3.5.0.40"' in body
    assert "<![CDATA[" in body
    assert "VAR_GLOBAL" in body
    assert "DI_Start" in body
    assert "END_VAR" in body
    assert "<Name>GVL_IO</Name>" in body


def test_export_codesys_xml_404_unknown_block(client_session):
    client, session = client_session

    response = client.get("/api/gvl/9999/codesys-xml")
    assert response.status_code == 404


def test_export_codesys_xml_escapes_block_name_and_sanitizes_filename(client_session):
    client, session = client_session
    project = Project(name="P1")
    session.add(project)
    session.commit()
    session.refresh(project)
    block = GVLBlock(project_id=project.id, name='GVL & <Main>\r\n"Quoted"', gvl_type="IO")
    session.add(block)
    session.commit()
    session.refresh(block)

    response = client.get(f"/api/gvl/{block.id}/codesys-xml")

    assert response.status_code == 200
    assert "<Name>GVL &amp; &lt;Main&gt;\r\n\"Quoted\"</Name>" in response.text
    header = response.headers["content-disposition"]
    assert "\r" not in header
    assert "\n" not in header
    assert "filename*=UTF-8''GVL%20%26%20%3CMain%3E%20%22Quoted%22.xml" in header
    assert "filename=\"GVL_Main_Quoted.xml\"" in header


def test_generate_gvl_uses_manual_card_base_addresses(client_session):
    client, session = client_session
    project = Project(name="P1")
    session.add(project)
    session.commit()
    session.refresh(project)
    block = GVLBlock(project_id=project.id, name="GVL_IO", gvl_type="IO")
    session.add(block)
    session.commit()
    session.refresh(block)
    signal = Signal(gvl_block_id=block.id, name="AI_Manual", plc_data_type="INT", signal_type="AI")
    session.add(signal)
    session.commit()
    session.refresh(signal)

    from plc_tool.backend.db_models import ChannelAssignment, HardwareCard

    card = HardwareCard(
        gvl_block_id=block.id,
        card_type="750-455",
        channel_count=4,
        signal_type="AI",
        manual_input_address_base="%IW13",
    )
    session.add(card)
    session.commit()
    session.refresh(card)
    session.add(ChannelAssignment(card_id=card.id, channel_index=1, signal_id=signal.id))
    session.commit()

    response = client.post(f"/api/generate/gvl/{block.id}")

    assert response.status_code == 200
    assert "AI_Manual AT %IW14 : INT;" in response.json()["code"]
