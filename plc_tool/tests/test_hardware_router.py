from collections.abc import Generator

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import ChannelAssignment, GVLBlock, Project, Signal
from plc_tool.backend.routers import generate, gvl, hardware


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
    app.include_router(gvl.router, prefix="/api/gvl")
    app.include_router(hardware.router, prefix="/api/hardware")
    app.include_router(generate.router, prefix="/api")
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


def test_hardware_card_crud_and_assignment_derives_address():
    client, session = make_client()
    block = seed_gvl(session)
    signal = Signal(gvl_block_id=block.id, name="Level", plc_data_type="INT", signal_type="AI")
    session.add(signal)
    session.commit()
    session.refresh(signal)

    created = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={
            "manufacturer": "WAGO",
            "card_type": "750-467",
            "slot": 0,
            "rack": 0,
            "channel_count": 4,
            "signal_type": "AI",
            "analog_signal_type": "4-20mA",
        },
    )
    assert created.status_code == 201
    card_id = created.json()["id"]

    assigned = client.post(
        f"/api/hardware/cards/{card_id}/assignments",
        json={"channel_index": 2, "signal_id": signal.id},
    )
    assert assigned.status_code == 201
    assert assigned.json()["derived_address"] == "%IW2"
    session.refresh(signal)
    assert signal.address == "%IW2"
    assert signal.io_card_identifier == "A01"
    assert signal.channel_on_card == "2"
    assert signal.card_type == "750-467"

    generated = client.post(f"/api/generate/gvl/{block.id}")
    assert "Level AT %IW2 : INT;" in generated.json()["code"]


def test_hardware_library_includes_common_wago_cards():
    client, _ = make_client()

    response = client.get("/api/hardware/library")

    assert response.status_code == 200
    cards = response.json()
    card_types = {card["card_type"] for card in cards}
    assert {"750-430", "750-530", "750-455", "750-467", "750-554", "750-559"}.issubset(card_types)
    assert next(card for card in cards if card["card_type"] == "750-467")["analog_signal_type"] == "4-20mA"


def test_project_cards_lists_cards_across_gvl_blocks():
    client, session = make_client()
    block_a = seed_gvl(session)
    block_b = GVLBlock(project_id=block_a.project_id, name="GVL_DO", gvl_type="IO")
    session.add(block_b)
    session.commit()
    session.refresh(block_b)

    client.post(f"/api/hardware/gvl/{block_a.id}/cards", json={"card_type": "750-430", "channel_count": 8, "signal_type": "DI"})
    client.post(f"/api/hardware/gvl/{block_b.id}/cards", json={"card_type": "750-530", "channel_count": 8, "signal_type": "DO"})

    response = client.get(f"/api/hardware/projects/{block_a.project_id}/cards")

    assert response.status_code == 200
    assert [card["card_type"] for card in response.json()] == ["750-430", "750-530"]


def test_created_cards_get_next_io_name_and_unique_slot():
    client, session = make_client()
    block = seed_gvl(session)

    first = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-430", "channel_count": 8, "signal_type": "DI"},
    ).json()
    second = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-530", "slot": 0, "channel_count": 8, "signal_type": "DO"},
    ).json()

    assert first["io_name"] == "A01"
    assert first["slot"] == 0
    assert second["io_name"] == "A02"
    assert second["slot"] == 1


def test_updating_slot_shifts_other_cards_and_recalculates_addresses():
    client, session = make_client()
    block = seed_gvl(session)
    signal_a = Signal(gvl_block_id=block.id, name="A", plc_data_type="BOOL", signal_type="DI")
    signal_b = Signal(gvl_block_id=block.id, name="B", plc_data_type="BOOL", signal_type="DI")
    session.add(signal_a)
    session.add(signal_b)
    session.commit()
    session.refresh(signal_a)
    session.refresh(signal_b)
    card_a = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-430", "slot": 0, "channel_count": 8, "signal_type": "DI"},
    ).json()
    card_b = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-430", "slot": 1, "channel_count": 8, "signal_type": "DI"},
    ).json()
    client.post(f"/api/hardware/cards/{card_a['id']}/assignments", json={"channel_index": 0, "signal_id": signal_a.id})
    client.post(f"/api/hardware/cards/{card_b['id']}/assignments", json={"channel_index": 0, "signal_id": signal_b.id})

    moved = client.put(f"/api/hardware/cards/{card_b['id']}", json={"slot": 0})

    assert moved.status_code == 200
    cards = client.get(f"/api/hardware/gvl/{block.id}/cards").json()
    assert [(card["id"], card["slot"]) for card in cards] == [(card_b["id"], 0), (card_a["id"], 1)]
    session.refresh(signal_a)
    session.refresh(signal_b)
    assert signal_b.address == "%IX0.0"
    assert signal_a.address == "%IX1.0"


def test_assignment_rejects_signal_type_mismatch():
    client, session = make_client()
    block = seed_gvl(session)
    signal = Signal(gvl_block_id=block.id, name="Start", plc_data_type="BOOL", signal_type="DO")
    session.add(signal)
    session.commit()
    session.refresh(signal)

    card_id = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-430", "channel_count": 8, "signal_type": "DI"},
    ).json()["id"]

    response = client.post(
        f"/api/hardware/cards/{card_id}/assignments",
        json={"channel_index": 0, "signal_id": signal.id},
    )

    assert response.status_code == 422
    assert "Signal type DO does not match card type DI" in response.json()["detail"]


def test_assignment_rejects_analog_type_mismatch():
    client, session = make_client()
    block = seed_gvl(session)
    signal = Signal(
        gvl_block_id=block.id,
        name="Level",
        plc_data_type="INT",
        signal_type="AI",
        analog_signal_type="0-10V",
    )
    session.add(signal)
    session.commit()
    session.refresh(signal)

    card_id = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={
            "card_type": "750-467",
            "channel_count": 4,
            "signal_type": "AI",
            "analog_signal_type": "4-20mA",
        },
    ).json()["id"]

    response = client.post(
        f"/api/hardware/cards/{card_id}/assignments",
        json={"channel_index": 0, "signal_id": signal.id},
    )

    assert response.status_code == 422
    assert "Analog signal type 0-10V does not match card analog type 4-20mA" in response.json()["detail"]


def test_delete_assigned_signal_removes_channel_assignment():
    client, session = make_client()
    block = seed_gvl(session)
    signal = Signal(gvl_block_id=block.id, name="Start", plc_data_type="BOOL", signal_type="DI")
    session.add(signal)
    session.commit()
    session.refresh(signal)
    card_id = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-430", "channel_count": 8, "signal_type": "DI"},
    ).json()["id"]
    assignment_id = client.post(
        f"/api/hardware/cards/{card_id}/assignments",
        json={"channel_index": 0, "signal_id": signal.id},
    ).json()["id"]

    response = client.delete(f"/api/gvl/signals/{signal.id}")

    assert response.status_code == 204
    assert session.get(Signal, signal.id) is None
    assert session.get(ChannelAssignment, assignment_id) is None


def test_delete_card_clears_assigned_signal_hardware_fields():
    client, session = make_client()
    block = seed_gvl(session)
    signal = Signal(gvl_block_id=block.id, name="Valve", plc_data_type="BOOL", signal_type="DO")
    session.add(signal)
    session.commit()
    session.refresh(signal)
    card_id = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={
            "plc_name": "PLC1",
            "plc_location": "Panel A",
            "io_name": "A01",
            "card_type": "750-530",
            "channel_count": 8,
            "signal_type": "DO",
        },
    ).json()["id"]
    client.post(
        f"/api/hardware/cards/{card_id}/assignments",
        json={"channel_index": 3, "signal_id": signal.id},
    )
    session.refresh(signal)
    assert signal.address == "%QX0.3"
    assert signal.io_card_identifier == "A01"

    response = client.delete(f"/api/hardware/cards/{card_id}")

    assert response.status_code == 204
    session.refresh(signal)
    assert signal.address == ""
    assert signal.plc_identifier == ""
    assert signal.plc_location == ""
    assert signal.io_card_identifier == ""
    assert signal.channel_on_card == ""
    assert signal.card_type == ""


def test_delete_missing_card_is_idempotent():
    client, _ = make_client()

    response = client.delete("/api/hardware/cards/999")

    assert response.status_code == 204


def test_delete_channel_assignment_clears_signal_hardware_fields():
    client, session = make_client()
    block = seed_gvl(session)
    signal = Signal(gvl_block_id=block.id, name="Run", plc_data_type="BOOL", signal_type="DI")
    session.add(signal)
    session.commit()
    session.refresh(signal)
    card_id = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"io_name": "A02", "card_type": "750-430", "channel_count": 8, "signal_type": "DI"},
    ).json()["id"]
    assignment_id = client.post(
        f"/api/hardware/cards/{card_id}/assignments",
        json={"channel_index": 4, "signal_id": signal.id},
    ).json()["id"]
    session.refresh(signal)
    assert signal.address == "%IX0.4"

    response = client.delete(f"/api/hardware/cards/{card_id}/assignments/4")

    assert response.status_code == 204
    assert session.get(ChannelAssignment, assignment_id) is None
    session.refresh(signal)
    assert signal.address == ""
    assert signal.io_card_identifier == ""
