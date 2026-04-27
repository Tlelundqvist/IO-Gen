import pytest
from collections.abc import Generator

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import GVLBlock, Project, Signal
from plc_tool.backend.routers import reports


@pytest.fixture()
def client_session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    session = Session(engine)

    def override() -> Generator[Session, None, None]:
        yield session

    app = FastAPI()
    app.dependency_overrides[get_session] = override
    app.include_router(reports.router, prefix="/api/reports")
    yield TestClient(app), session
    session.close()


def _seed(session: Session) -> Project:
    project = Project(name="PlantA")
    session.add(project)
    session.commit()
    session.refresh(project)
    block = GVLBlock(project_id=project.id, name="GVL_IO", gvl_type="IO")
    session.add(block)
    session.commit()
    session.refresh(block)
    session.add(Signal(
        gvl_block_id=block.id, name="DI_Start", plc_data_type="BOOL",
        signal_type="DI", description="Start PB"
    ))
    session.commit()
    return project


def test_project_io_test_returns_xlsx(client_session):
    client, session = client_session
    project = _seed(session)

    response = client.get(f"/api/reports/projects/{project.id}/io-test")
    assert response.status_code == 200
    assert "openxmlformats" in response.headers["content-type"]
    assert "attachment" in response.headers.get("content-disposition", "")
    assert "PlantA_io_test.xlsx" in response.headers.get("content-disposition", "")


def test_project_io_test_404_unknown_project(client_session):
    client, _ = client_session
    response = client.get("/api/reports/projects/9999/io-test")
    assert response.status_code == 404


def test_project_csv_returns_all_signals(client_session):
    client, session = client_session
    project = _seed(session)

    response = client.get(f"/api/reports/projects/{project.id}/export-csv")
    assert response.status_code == 200
    assert "text/csv" in response.headers["content-type"]
    assert "DI_Start" in response.text
    assert "GVL_IO" in response.text
    assert "attachment" in response.headers.get("content-disposition", "")
    assert "PlantA_signals.csv" in response.headers.get("content-disposition", "")


def test_project_csv_headers_present(client_session):
    client, session = client_session
    project = _seed(session)

    response = client.get(f"/api/reports/projects/{project.id}/export-csv")
    first_line = response.text.splitlines()[0]
    assert "Name" in first_line
    assert "SignalType" in first_line


def test_project_csv_404_unknown_project(client_session):
    client, _ = client_session
    response = client.get("/api/reports/projects/9999/export-csv")
    assert response.status_code == 404


def test_project_csv_sanitizes_content_disposition_filename(client_session):
    client, session = client_session
    project = _seed(session)
    project.name = 'Åä "Line\r\nBreak"'
    session.add(project)
    session.commit()

    response = client.get(f"/api/reports/projects/{project.id}/export-csv")

    header = response.headers["content-disposition"]
    assert "\r" not in header
    assert "\n" not in header
    assert "filename*=UTF-8''" in header
    assert "filename=\"Aa_Line_Break_signals.csv\"" in header


def test_project_csv_supports_comma_delimiter(client_session):
    client, session = client_session
    project = _seed(session)

    response = client.get(f"/api/reports/projects/{project.id}/export-csv?delimiter=%2C")

    assert response.status_code == 200
    assert response.text.splitlines()[0] == "GVL,Name,SignalType,DataType,Address,Description,System,EngineeringUnit"
    assert ",DI_Start,DI,BOOL," in response.text
