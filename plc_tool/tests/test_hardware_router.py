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
    assert assigned.json()["derived_address"] == "%IW3"
    session.refresh(signal)
    assert signal.address == "%IW3"
    assert signal.io_card_identifier == "A01"
    assert signal.channel_on_card == "2"
    assert signal.card_type == "750-467"

    generated = client.post(f"/api/generate/gvl/{block.id}")
    assert "Level AT %IW3 : INT;" in generated.json()["code"]


def test_hardware_library_includes_common_wago_cards():
    client, _ = make_client()

    response = client.get("/api/hardware/library")

    assert response.status_code == 200
    cards = response.json()
    card_types = {card["card_type"] for card in cards}
    assert {
        "750-430",
        "750-530",
        "750-455",
        "750-467",
        "750-554",
        "750-559",
        "750-600",
        "750-624",
        "750-626",
        "750-658",
        "750-495",
        "750-495/000-001",
    }.issubset(card_types)
    assert next(card for card in cards if card["card_type"] == "750-467")["analog_signal_type"] == "4-20mA"
    assert next(card for card in cards if card["card_type"] == "750-658")["signal_type"] == "COMM"
    assert next(card for card in cards if card["card_type"] == "750-626")["signal_type"] == "SYSTEM"
    power_meter = next(card for card in cards if card["card_type"] == "750-495")
    assert power_meter["signal_type"] == "MEASURE"
    assert power_meter["process_input_bytes"] == 24
    assert power_meter["process_output_bytes"] == 24


def test_system_modules_do_not_shift_addresses_but_comm_modules_use_library_width():
    client, session = make_client()
    block = seed_gvl(session)

    supply_filter = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-626", "channel_count": 0, "signal_type": "SYSTEM"},
    )
    can_gateway = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-658", "channel_count": 0, "signal_type": "COMM"},
    )

    assert supply_filter.status_code == 201
    assert can_gateway.status_code == 201
    assert supply_filter.json()["process_input_bytes"] == 0
    assert supply_filter.json()["process_output_bytes"] == 0
    assert can_gateway.json()["process_input_bytes"] == 24
    assert can_gateway.json()["process_output_bytes"] == 24


def test_power_measurement_module_shifts_following_input_and_output_addresses():
    client, session = make_client()
    block = seed_gvl(session)
    di_signal = Signal(gvl_block_id=block.id, name="Ready", plc_data_type="BOOL", signal_type="DI")
    do_signal = Signal(gvl_block_id=block.id, name="Run", plc_data_type="BOOL", signal_type="DO")
    session.add(di_signal)
    session.add(do_signal)
    session.commit()
    session.refresh(di_signal)
    session.refresh(do_signal)

    client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={
            "card_type": "750-495",
            "slot": 0,
            "channel_count": 0,
            "signal_type": "MEASURE",
            "process_input_bytes": 24,
            "process_output_bytes": 24,
        },
    )
    di_card = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-1405", "slot": 1, "channel_count": 16, "signal_type": "DI"},
    ).json()
    do_card = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-1504", "slot": 2, "channel_count": 16, "signal_type": "DO"},
    ).json()

    di_assignment = client.post(
        f"/api/hardware/cards/{di_card['id']}/assignments",
        json={"channel_index": 0, "signal_id": di_signal.id},
    )
    do_assignment = client.post(
        f"/api/hardware/cards/{do_card['id']}/assignments",
        json={"channel_index": 0, "signal_id": do_signal.id},
    )

    assert di_assignment.status_code == 201
    assert do_assignment.status_code == 201
    assert di_assignment.json()["derived_address"] == "%IX26.0"
    assert do_assignment.json()["derived_address"] == "%QX24.0"


def test_codesys_kbus_addresses_match_can_analog_digital_rack_example():
    client, session = make_client()
    block = seed_gvl(session)
    ai_first = Signal(gvl_block_id=block.id, name="Freq", plc_data_type="INT", signal_type="AI", analog_signal_type="4-20mA")
    ai_last = Signal(gvl_block_id=block.id, name="Temp", plc_data_type="INT", signal_type="AI", analog_signal_type="4-20mA")
    di_first = Signal(gvl_block_id=block.id, name="GridOK", plc_data_type="BOOL", signal_type="DI")
    di_second_card = Signal(gvl_block_id=block.id, name="OutletL1", plc_data_type="BOOL", signal_type="DI")
    do_signal = Signal(gvl_block_id=block.id, name="Reset", plc_data_type="BOOL", signal_type="DO")
    session.add(ai_first)
    session.add(ai_last)
    session.add(di_first)
    session.add(di_second_card)
    session.add(do_signal)
    session.commit()
    session.refresh(ai_first)
    session.refresh(ai_last)
    session.refresh(di_first)
    session.refresh(di_second_card)
    session.refresh(do_signal)

    client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-658", "channel_count": 0, "signal_type": "COMM"},
    )
    ai_card = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-455", "channel_count": 4, "signal_type": "AI"},
    ).json()
    first_di_card = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-1405", "channel_count": 16, "signal_type": "DI"},
    ).json()
    second_di_card = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-1405", "channel_count": 16, "signal_type": "DI"},
    ).json()
    do_card = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-1504", "channel_count": 16, "signal_type": "DO"},
    ).json()

    assert client.post(f"/api/hardware/cards/{ai_card['id']}/assignments", json={"channel_index": 0, "signal_id": ai_first.id}).json()["derived_address"] == "%IW13"
    assert client.post(f"/api/hardware/cards/{ai_card['id']}/assignments", json={"channel_index": 3, "signal_id": ai_last.id}).json()["derived_address"] == "%IW16"
    assert client.post(f"/api/hardware/cards/{first_di_card['id']}/assignments", json={"channel_index": 0, "signal_id": di_first.id}).json()["derived_address"] == "%IX34.0"
    assert client.post(f"/api/hardware/cards/{second_di_card['id']}/assignments", json={"channel_index": 0, "signal_id": di_second_card.id}).json()["derived_address"] == "%IX36.0"
    assert client.post(f"/api/hardware/cards/{do_card['id']}/assignments", json={"channel_index": 6, "signal_id": do_signal.id}).json()["derived_address"] == "%QX24.6"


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


def test_io_names_are_derived_from_position_through_a10():
    client, session = make_client()
    block = seed_gvl(session)

    cards = [
        client.post(
            f"/api/hardware/gvl/{block.id}/cards",
            json={"card_type": "750-430", "channel_count": 8, "signal_type": "DI"},
        ).json()
        for _ in range(10)
    ]

    assert [card["io_name"] for card in cards] == [
        "A01",
        "A02",
        "A03",
        "A04",
        "A05",
        "A06",
        "A07",
        "A08",
        "A09",
        "A10",
    ]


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
    assert [(card["id"], card["slot"], card["io_name"]) for card in cards] == [
        (card_b["id"], 0, "A01"),
        (card_a["id"], 1, "A02"),
    ]
    session.refresh(signal_a)
    session.refresh(signal_b)
    assert signal_b.address == "%IX2.0"
    assert signal_b.io_card_identifier == "A01"
    assert signal_a.address == "%IX3.0"
    assert signal_a.io_card_identifier == "A02"


def test_input_process_image_is_shared_between_ai_and_di_cards():
    client, session = make_client()
    block = seed_gvl(session)
    ai_signal = Signal(gvl_block_id=block.id, name="Level", plc_data_type="INT", signal_type="AI")
    di_signal = Signal(gvl_block_id=block.id, name="Ready", plc_data_type="BOOL", signal_type="DI")
    session.add(ai_signal)
    session.add(di_signal)
    session.commit()
    session.refresh(ai_signal)
    session.refresh(di_signal)

    ai_card = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-457", "slot": 0, "channel_count": 4, "signal_type": "AI"},
    ).json()
    di_card = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-430", "slot": 1, "channel_count": 8, "signal_type": "DI"},
    ).json()

    ai_assignment = client.post(
        f"/api/hardware/cards/{ai_card['id']}/assignments",
        json={"channel_index": 0, "signal_id": ai_signal.id},
    )
    di_assignment = client.post(
        f"/api/hardware/cards/{di_card['id']}/assignments",
        json={"channel_index": 0, "signal_id": di_signal.id},
    )

    assert ai_assignment.status_code == 201
    assert di_assignment.status_code == 201
    assert ai_assignment.json()["derived_address"] == "%IW1"
    assert di_assignment.json()["derived_address"] == "%IX10.0"
    session.refresh(ai_signal)
    session.refresh(di_signal)
    assert ai_signal.address == "%IW1"
    assert di_signal.address == "%IX10.0"


def test_output_process_image_is_shared_between_ao_and_do_cards():
    client, session = make_client()
    block = seed_gvl(session)
    ao_signal = Signal(gvl_block_id=block.id, name="Setpoint", plc_data_type="INT", signal_type="AO")
    do_signal = Signal(gvl_block_id=block.id, name="Run", plc_data_type="BOOL", signal_type="DO")
    session.add(ao_signal)
    session.add(do_signal)
    session.commit()
    session.refresh(ao_signal)
    session.refresh(do_signal)

    ao_card = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-550", "slot": 0, "channel_count": 2, "signal_type": "AO"},
    ).json()
    do_card = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-530", "slot": 1, "channel_count": 8, "signal_type": "DO"},
    ).json()

    ao_assignment = client.post(
        f"/api/hardware/cards/{ao_card['id']}/assignments",
        json={"channel_index": 1, "signal_id": ao_signal.id},
    )
    do_assignment = client.post(
        f"/api/hardware/cards/{do_card['id']}/assignments",
        json={"channel_index": 0, "signal_id": do_signal.id},
    )

    assert ao_assignment.status_code == 201
    assert do_assignment.status_code == 201
    assert ao_assignment.json()["derived_address"] == "%QW1"
    assert do_assignment.json()["derived_address"] == "%QX4.0"
    session.refresh(ao_signal)
    session.refresh(do_signal)
    assert ao_signal.address == "%QW1"
    assert do_signal.address == "%QX4.0"


def test_physical_process_image_aligns_analog_inputs_to_word_boundary():
    client, session = make_client()
    block = seed_gvl(session)
    di_signal = Signal(gvl_block_id=block.id, name="Ready", plc_data_type="BOOL", signal_type="DI")
    ai_signal = Signal(gvl_block_id=block.id, name="Level", plc_data_type="INT", signal_type="AI")
    session.add(di_signal)
    session.add(ai_signal)
    session.commit()
    session.refresh(di_signal)
    session.refresh(ai_signal)

    di_card = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-430", "slot": 0, "channel_count": 8, "signal_type": "DI"},
    ).json()
    ai_card = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-455", "slot": 1, "channel_count": 4, "signal_type": "AI"},
    ).json()

    di_assignment = client.post(
        f"/api/hardware/cards/{di_card['id']}/assignments",
        json={"channel_index": 0, "signal_id": di_signal.id},
    )
    ai_assignment = client.post(
        f"/api/hardware/cards/{ai_card['id']}/assignments",
        json={"channel_index": 0, "signal_id": ai_signal.id},
    )

    assert di_assignment.status_code == 201
    assert ai_assignment.status_code == 201
    assert di_assignment.json()["derived_address"] == "%IX2.0"
    assert ai_assignment.json()["derived_address"] == "%IW2"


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
    assert signal.address == "%IX2.4"

    response = client.delete(f"/api/hardware/cards/{card_id}/assignments/4")

    assert response.status_code == 204
    assert session.get(ChannelAssignment, assignment_id) is None
    session.refresh(signal)
    assert signal.address == ""
    assert signal.io_card_identifier == ""


def test_locked_signal_address_survives_assignment_and_delete():
    client, session = make_client()
    block = seed_gvl(session)
    signal = Signal(gvl_block_id=block.id, name="ManualAI", plc_data_type="INT", signal_type="AI")
    session.add(signal)
    session.commit()
    session.refresh(signal)

    updated = client.put(f"/api/gvl/signals/{signal.id}", json={"address": "%IW99"})
    assert updated.status_code == 200
    assert updated.json()["address"] == "%IW99"
    assert updated.json()["address_locked"] is True

    card_id = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"card_type": "750-457", "channel_count": 4, "signal_type": "AI"},
    ).json()["id"]

    assigned = client.post(
        f"/api/hardware/cards/{card_id}/assignments",
        json={"channel_index": 0, "signal_id": signal.id},
    )
    assert assigned.status_code == 201
    assert assigned.json()["derived_address"] == "%IW1"
    session.refresh(signal)
    assert signal.address == "%IW99"


def test_assignment_can_create_signal_atomically():
    client, session = make_client()
    block = seed_gvl(session)
    card_id = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={"io_name": "A03", "card_type": "750-430", "channel_count": 8, "signal_type": "DI"},
    ).json()["id"]

    created = client.post(
        f"/api/hardware/cards/{card_id}/assignments",
        json={"channel_index": 2, "create_signal": True},
    )

    assert created.status_code == 201
    signal = session.get(Signal, created.json()["signal_id"])
    assert signal is not None
    assert signal.name == "DI_A01_02"
    assert signal.plc_data_type == "BOOL"
    assert signal.address == "%IX2.2"
    assert created.json()["derived_address"] == "%IX2.2"


def test_manual_word_base_address_derives_ai_channels_from_words():
    client, session = make_client()
    block = seed_gvl(session)
    signal = Signal(gvl_block_id=block.id, name="ManualAI", plc_data_type="INT", signal_type="AI")
    session.add(signal)
    session.commit()
    session.refresh(signal)

    card_id = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={
            "card_type": "750-455",
            "channel_count": 4,
            "signal_type": "AI",
            "manual_input_address_base": "%IW13",
        },
    ).json()["id"]

    assigned = client.post(
        f"/api/hardware/cards/{card_id}/assignments",
        json={"channel_index": 2, "signal_id": signal.id},
    )

    assert assigned.status_code == 201
    assert assigned.json()["derived_address"] == "%IW15"
    session.refresh(signal)
    assert signal.address == "%IW15"


def test_manual_bit_base_address_derives_di_channels_across_bytes():
    client, session = make_client()
    block = seed_gvl(session)
    signal = Signal(gvl_block_id=block.id, name="ManualDI", plc_data_type="BOOL", signal_type="DI")
    session.add(signal)
    session.commit()
    session.refresh(signal)

    card_id = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={
            "card_type": "750-1405",
            "channel_count": 16,
            "signal_type": "DI",
            "manual_input_address_base": "%IX34.0",
        },
    ).json()["id"]

    assigned = client.post(
        f"/api/hardware/cards/{card_id}/assignments",
        json={"channel_index": 9, "signal_id": signal.id},
    )

    assert assigned.status_code == 201
    assert assigned.json()["derived_address"] == "%IX35.1"
    session.refresh(signal)
    assert signal.address == "%IX35.1"


def test_manual_bit_base_address_derives_do_channels_across_bytes():
    client, session = make_client()
    block = seed_gvl(session)
    signal = Signal(gvl_block_id=block.id, name="ManualDO", plc_data_type="BOOL", signal_type="DO")
    session.add(signal)
    session.commit()
    session.refresh(signal)

    card_id = client.post(
        f"/api/hardware/gvl/{block.id}/cards",
        json={
            "card_type": "750-1504",
            "channel_count": 16,
            "signal_type": "DO",
            "manual_output_address_base": "%QX24.0",
        },
    ).json()["id"]

    assigned = client.post(
        f"/api/hardware/cards/{card_id}/assignments",
        json={"channel_index": 10, "signal_id": signal.id},
    )

    assert assigned.status_code == 201
    assert assigned.json()["derived_address"] == "%QX25.2"
    session.refresh(signal)
    assert signal.address == "%QX25.2"
