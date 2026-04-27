import io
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
    session.add(p); session.commit(); session.refresh(p)
    b = GVLBlock(project_id=p.id, name="GVL_IO", gvl_type="IO")
    session.add(b); session.commit(); session.refresh(b)
    return b


CSV_VALID = (
    "GVL;Name;SignalType;DataType;Address;Description;System;EngineeringUnit\n"
    "GVL_IO;DI_Start;DI;BOOL;%IX0.0;Start pushbutton;PUMP;\n"
    "GVL_IO;AI_Pressure;AI;REAL;%IW0;Discharge pressure;PUMP;bar\n"
)


def test_import_csv_creates_signals(client_session):
    client, session = client_session
    block = _seed_block(session)

    response = client.post(
        f"/api/gvl/gvl/{block.id}/signals/import-csv",
        files={"file": ("signals.csv", io.BytesIO(CSV_VALID.encode()), "text/csv")},
    )
    assert response.status_code == 201
    data = response.json()
    assert len(data) == 2
    names = [s["name"] for s in data]
    assert "DI_Start" in names
    assert "AI_Pressure" in names


def test_import_csv_skips_duplicates(client_session):
    client, session = client_session
    block = _seed_block(session)
    session.add(Signal(gvl_block_id=block.id, name="DI_Start", plc_data_type="BOOL", signal_type="DI"))
    session.commit()

    response = client.post(
        f"/api/gvl/gvl/{block.id}/signals/import-csv",
        files={"file": ("signals.csv", io.BytesIO(CSV_VALID.encode()), "text/csv")},
    )
    assert response.status_code == 201
    data = response.json()
    assert len(data) == 1
    assert data[0]["name"] == "AI_Pressure"


def test_import_csv_skips_invalid_identifiers(client_session):
    client, session = client_session
    block = _seed_block(session)
    csv_bad = "Name;SignalType;DataType\n123Bad;DI;BOOL\nDI_Good;DI;BOOL\n"

    response = client.post(
        f"/api/gvl/gvl/{block.id}/signals/import-csv",
        files={"file": ("signals.csv", io.BytesIO(csv_bad.encode()), "text/csv")},
    )
    assert response.status_code == 201
    assert len(response.json()) == 1
    assert response.json()[0]["name"] == "DI_Good"


def test_import_csv_handles_bom(client_session):
    client, session = client_session
    block = _seed_block(session)
    csv_bom = "\ufeffName;SignalType;DataType\nDI_ValveOpen;DI;BOOL\n"

    response = client.post(
        f"/api/gvl/gvl/{block.id}/signals/import-csv",
        files={"file": ("signals.csv", io.BytesIO(csv_bom.encode("utf-8-sig")), "text/csv")},
    )
    assert response.status_code == 201
    assert response.json()[0]["name"] == "DI_ValveOpen"


def test_import_csv_detects_comma_delimiter(client_session):
    client, session = client_session
    block = _seed_block(session)
    csv_comma = "Name,SignalType,DataType,Description\nDI_PumpRun,DI,BOOL,Run command\n"

    response = client.post(
        f"/api/gvl/gvl/{block.id}/signals/import-csv",
        files={"file": ("signals.csv", io.BytesIO(csv_comma.encode()), "text/csv")},
    )

    assert response.status_code == 201
    assert response.json()[0]["name"] == "DI_PumpRun"
