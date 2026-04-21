from collections.abc import Generator

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine, select
from sqlmodel.pool import StaticPool

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import GVLBlock, ModbusMapping, Project, Signal
from plc_tool.backend.routers.generate import router


def make_client() -> tuple[TestClient, Session]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    session = Session(engine)

    def override_session() -> Generator[Session, None, None]:
        yield session

    app = FastAPI()
    app.dependency_overrides[get_session] = override_session
    app.include_router(router, prefix="/api")
    return TestClient(app), session


def seed_block_with_signals(session: Session) -> tuple[GVLBlock, list[Signal]]:
    project = Project(name="P1")
    session.add(project)
    session.commit()
    session.refresh(project)
    block = GVLBlock(project_id=project.id, name="GVL_IO", gvl_type="IO")
    session.add(block)
    session.commit()
    session.refresh(block)
    signals = [
        Signal(gvl_block_id=block.id, name="DI_1", plc_data_type="BOOL", signal_type="DI", description="Run fb"),
        Signal(gvl_block_id=block.id, name="AO_1", plc_data_type="REAL", signal_type="AO", description="Setpoint"),
        Signal(gvl_block_id=block.id, name="AO_2", plc_data_type="INT", signal_type="AO", description="Mode"),
    ]
    for signal in signals:
        session.add(signal)
    session.commit()
    for signal in signals:
        session.refresh(signal)
    return block, signals


def test_auto_assign_saves_mappings_without_overwriting_manual_addresses():
    client, session = make_client()
    block, signals = seed_block_with_signals(session)
    manual = ModbusMapping(
        gvl_block_id=block.id,
        signal_id=signals[1].id,
        register_type="HR",
        register_address=1,
        data_type="REAL",
        manual=True,
    )
    session.add(manual)
    session.commit()

    response = client.post(f"/api/modbus/{block.id}/auto")

    assert response.status_code == 201
    rows = response.json()
    assert len(rows) == 3
    mappings = session.exec(select(ModbusMapping).order_by(ModbusMapping.signal_id)).all()
    assert [(m.signal_id, m.register_type, m.register_address, m.manual) for m in mappings] == [
        (signals[0].id, "DI", 1, False),
        (signals[1].id, "HR", 1, True),
        (signals[2].id, "HR", 3, False),
    ]


def test_get_manual_override_and_csv_export_use_semicolon_separator():
    client, session = make_client()
    block, signals = seed_block_with_signals(session)
    mapping = ModbusMapping(
        gvl_block_id=block.id,
        signal_id=signals[0].id,
        register_type="DI",
        register_address=1,
        data_type="BOOL",
    )
    session.add(mapping)
    session.commit()
    session.refresh(mapping)

    updated = client.put(
        f"/api/modbus/mapping/{mapping.id}",
        json={"register_type": "CO", "register_address": 7, "data_type": "BOOL", "manual": True},
    )
    assert updated.status_code == 200
    assert updated.json()["manual"] is True
    assert updated.json()["register_type"] == "CO"

    listed = client.get(f"/api/modbus/{block.id}")
    assert listed.status_code == 200
    assert listed.json()[0]["register_address"] == 7

    exported = client.get(f"/api/modbus/{block.id}/export")
    assert exported.status_code == 200
    assert exported.text.splitlines() == [
        "Tag;RegisterType;Address;DataType;ScaleFactor;Description",
        "DI_1;CO;7;BOOL;1.0;Run fb",
    ]
