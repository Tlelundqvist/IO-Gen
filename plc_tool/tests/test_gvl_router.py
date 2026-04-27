from collections.abc import Generator

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine, select
from sqlmodel.pool import StaticPool

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import ChannelAssignment, GVLBlock, Project, Signal
from plc_tool.backend.routers import generate, gvl, hardware


def make_client() -> tuple[TestClient, Session]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    session = Session(engine)

    def override() -> Generator[Session, None, None]:
        yield session

    app = FastAPI()
    app.dependency_overrides[get_session] = override
    app.include_router(gvl.router, prefix="/api/gvl")
    app.include_router(hardware.router, prefix="/api/hardware")
    app.include_router(generate.router, prefix="/api")
    return TestClient(app), session


def seed_block(session: Session) -> GVLBlock:
    project = Project(name="P1")
    session.add(project)
    session.commit()
    session.refresh(project)
    block = GVLBlock(project_id=project.id, name="GVL_IO", gvl_type="IO")
    session.add(block)
    session.commit()
    session.refresh(block)
    return block


def test_create_signal_can_attach_to_card_channel():
    client, session = make_client()
    block = seed_block(session)
    card = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"io_name": "A01", "card_type": "750-430", "channel_count": 8, "signal_type": "DI"},
    ).json()

    response = client.post(
        f"/api/gvl/gvl/{block.id}/signals",
        json={
            "name": "DI_Start",
            "plc_data_type": "BOOL",
            "signal_type": "DI",
            "attach_to_card_id": card["id"],
            "attach_to_channel_index": 3,
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["address"] == "%IX2.3"
    assert body["io_card_identifier"] == "A01"
    assert body["channel_on_card"] == "3"
    assignment = session.exec(select(ChannelAssignment).where(ChannelAssignment.signal_id == body["id"])).one()
    assert assignment.card_id == card["id"]
    assert assignment.channel_index == 3


def test_gvl_stats_counts_signals_cards_and_assignments():
    client, session = make_client()
    block = seed_block(session)
    signal = Signal(gvl_block_id=block.id, name="DI_Run", plc_data_type="BOOL", signal_type="DI")
    session.add(signal)
    session.commit()
    session.refresh(signal)
    card = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-430", "channel_count": 8, "signal_type": "DI"},
    ).json()
    client.post(
        f"/api/hardware/cards/{card['id']}/assignments",
        json={"channel_index": 0, "signal_id": signal.id},
    )

    response = client.get(f"/api/gvl/{block.id}/stats")

    assert response.status_code == 200
    assert response.json() == {
        "gvl_id": block.id,
        "signal_count": 1,
        "card_count": 1,
        "assignment_count": 1,
    }


def test_reorder_signals_updates_sort_order_in_single_request():
    client, session = make_client()
    block = seed_block(session)
    signals = [
        Signal(gvl_block_id=block.id, name="DI_A", plc_data_type="BOOL", signal_type="DI", sort_order=0),
        Signal(gvl_block_id=block.id, name="DI_B", plc_data_type="BOOL", signal_type="DI", sort_order=1),
        Signal(gvl_block_id=block.id, name="DI_C", plc_data_type="BOOL", signal_type="DI", sort_order=2),
    ]
    for signal in signals:
        session.add(signal)
    session.commit()
    for signal in signals:
        session.refresh(signal)

    response = client.post(
        f"/api/gvl/{block.id}/signals/reorder",
        json={"order": [signals[2].id, signals[0].id, signals[1].id]},
    )

    assert response.status_code == 204
    listed = client.get(f"/api/gvl/gvl/{block.id}/signals").json()
    assert [row["name"] for row in listed] == ["DI_C", "DI_A", "DI_B"]


def test_batch_update_signals_updates_multiple_rows():
    client, session = make_client()
    block = seed_block(session)
    signals = [
        Signal(gvl_block_id=block.id, name="DI_A", plc_data_type="BOOL", signal_type="DI", sort_order=0),
        Signal(gvl_block_id=block.id, name="DI_B", plc_data_type="BOOL", signal_type="DI", sort_order=1),
    ]
    for signal in signals:
        session.add(signal)
    session.commit()
    for signal in signals:
        session.refresh(signal)

    response = client.put(
        f"/api/gvl/gvl/{block.id}/signals/batch",
        json={
            "updates": [
                {"signal_id": signals[0].id, "field": "system", "value": "SYS_1"},
                {"signal_id": signals[1].id, "field": "engineering_unit", "value": "bar"},
            ]
        },
    )

    assert response.status_code == 200
    session.refresh(signals[0])
    session.refresh(signals[1])
    assert signals[0].system == "SYS_1"
    assert signals[1].engineering_unit == "bar"


def test_batch_update_rejects_non_editable_field():
    client, session = make_client()
    block = seed_block(session)
    signal = Signal(gvl_block_id=block.id, name="DI_A", plc_data_type="BOOL", signal_type="DI", sort_order=0)
    session.add(signal)
    session.commit()
    session.refresh(signal)

    response = client.put(
        f"/api/gvl/gvl/{block.id}/signals/batch",
        json={"updates": [{"signal_id": signal.id, "field": "address", "value": "%IX0.0"}]},
    )

    assert response.status_code == 422


def test_import_st_addresses_updates_and_locks_existing_signals():
    client, session = make_client()
    block = seed_block(session)
    existing = Signal(
        gvl_block_id=block.id,
        name="GDS_MSB_Humidity_Batt_Comp_Raw",
        plc_data_type="INT",
        signal_type="AI",
        address="%IW0",
    )
    untouched = Signal(gvl_block_id=block.id, name="DI_Other", plc_data_type="BOOL", signal_type="DI")
    session.add(existing)
    session.add(untouched)
    session.commit()
    session.refresh(existing)
    session.refresh(untouched)

    response = client.post(
        f"/api/gvl/gvl/{block.id}/signals/import-st-addresses",
        json={
            "text": """
VAR_GLOBAL
    GDS_MSB_Humidity_Batt_Comp_Raw AT %IW14 : INT; //AI D01_A3.
    Unknown_From_Other_GVL AT %IX34.0 : BOOL;
END_VAR
"""
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["matched"] == 1
    assert body["skipped"] == 1
    assert body["updated_signal_ids"] == [existing.id]
    session.refresh(existing)
    session.refresh(untouched)
    assert existing.address == "%IW14"
    assert existing.address_locked is True
    assert untouched.address == ""
    assert untouched.address_locked is False
