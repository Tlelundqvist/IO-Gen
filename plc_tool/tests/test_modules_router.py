from collections.abc import Generator

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine, select
from sqlmodel.pool import StaticPool

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import FBModule, FBSignalTemplate, GVLBlock, Project, Signal
from plc_tool.backend.routers.modules import router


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
    app.include_router(router, prefix="/api/modules")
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


def test_create_requires_fb_prefix_and_lists_modules():
    client, _ = make_client()

    invalid = client.post("/api/modules/", json={"name": "Pump", "description": "", "category": ""})
    assert invalid.status_code == 422

    created = client.post(
        "/api/modules/",
        json={"name": "FB_Pump", "description": "Pump block", "category": "Motors"},
    )
    assert created.status_code == 201
    assert created.json()["name"] == "FB_Pump"

    listed = client.get("/api/modules/")
    assert listed.status_code == 200
    assert [module["name"] for module in listed.json()] == ["FB_Pump"]
    assert listed.json()[0]["usage_count"] == 0
    assert listed.json()[0]["signal_count"] == 0


def test_get_module_includes_signal_templates_and_updates_metadata():
    client, _ = make_client()
    module_id = client.post("/api/modules/", json={"name": "FB_Valve"}).json()["id"]
    signal = client.post(
        f"/api/modules/{module_id}/signals",
        json={
            "name_suffix": "OpenCmd",
            "plc_data_type": "BOOL",
            "signal_type": "DO",
            "sort_order": 5,
        },
    )
    assert signal.status_code == 201

    updated = client.put(
        f"/api/modules/{module_id}",
        json={"description": "Valve module", "category": "Valves"},
    )
    assert updated.status_code == 200
    assert updated.json()["description"] == "Valve module"

    detail = client.get(f"/api/modules/{module_id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["name"] == "FB_Valve"
    assert body["usage_count"] == 0
    assert body["signal_count"] == 1
    assert body["signal_templates"][0]["name_suffix"] == "OpenCmd"


def test_signal_template_update_delete_and_module_delete_cascades():
    client, session = make_client()
    module_id = client.post("/api/modules/", json={"name": "FB_Motor"}).json()["id"]
    template_id = client.post(
        f"/api/modules/{module_id}/signals",
        json={"name_suffix": "Run", "plc_data_type": "BOOL", "signal_type": "DO"},
    ).json()["id"]

    updated = client.put(
        f"/api/modules/signals/{template_id}",
        json={"name_suffix": "RunCmd", "notes": "Start command"},
    )
    assert updated.status_code == 200
    assert updated.json()["name_suffix"] == "RunCmd"

    deleted = client.delete(f"/api/modules/signals/{template_id}")
    assert deleted.status_code == 204
    assert session.get(FBSignalTemplate, template_id) is None

    template_id = client.post(
        f"/api/modules/{module_id}/signals",
        json={"name_suffix": "Fault", "plc_data_type": "BOOL", "signal_type": "DI"},
    ).json()["id"]
    module_deleted = client.delete(f"/api/modules/{module_id}")
    assert module_deleted.status_code == 204
    assert session.get(FBModule, module_id) is None
    assert session.get(FBSignalTemplate, template_id) is None


def test_instantiate_creates_prefixed_signals_and_is_atomic():
    client, session = make_client()
    block = seed_gvl(session)
    module_id = client.post("/api/modules/", json={"name": "FB_Pump"}).json()["id"]
    client.post(
        f"/api/modules/{module_id}/signals",
        json={"name_suffix": "RunCmd", "plc_data_type": "BOOL", "signal_type": "DO", "sort_order": 1},
    )
    client.post(
        f"/api/modules/{module_id}/signals",
        json={
            "name_suffix": "Speed",
            "plc_data_type": "REAL",
            "signal_type": "AO",
            "analog_signal_type": "4-20mA",
            "sort_order": 2,
        },
    )

    created = client.post(
        f"/api/modules/{module_id}/instantiate",
        json={"gvl_block_id": block.id, "prefix": "P101"},
    )
    assert created.status_code == 201
    ids = created.json()
    assert len(ids) == 2
    assert client.get(f"/api/modules/{module_id}").json()["usage_count"] == 1
    signals = session.exec(select(Signal).order_by(Signal.sort_order)).all()
    assert [signal.name for signal in signals] == ["P101_RunCmd", "P101_Speed"]
    assert signals[1].analog_signal_type == "4-20mA"

    failed = client.post(
        f"/api/modules/{module_id}/instantiate",
        json={"gvl_block_id": 99999, "prefix": "BAD"},
    )
    assert failed.status_code == 404
    assert len(session.exec(select(Signal)).all()) == 2


def test_from_gvl_creates_module_and_strips_common_prefix_ending_in_underscore():
    client, session = make_client()
    block = seed_gvl(session)
    signal_a = Signal(
        gvl_block_id=block.id,
        name="P201_RunCmd",
        description="Run",
        plc_data_type="BOOL",
        signal_type="DO",
        sort_order=1,
    )
    signal_b = Signal(
        gvl_block_id=block.id,
        name="P201_Fault",
        description="Fault",
        plc_data_type="BOOL",
        signal_type="DI",
        normal_state="NC",
        sort_order=2,
    )
    session.add(signal_a)
    session.add(signal_b)
    session.commit()
    session.refresh(signal_a)
    session.refresh(signal_b)

    created = client.post(
        "/api/modules/from-gvl",
        json={
            "gvl_block_id": block.id,
            "signal_ids": [signal_a.id, signal_b.id],
            "module_name": "FB_Pump",
        },
    )

    assert created.status_code == 201
    body = created.json()
    assert body["name"] == "FB_Pump"
    assert [t["name_suffix"] for t in body["signal_templates"]] == ["RunCmd", "Fault"]
    assert [t["normal_state"] for t in body["signal_templates"]] == ["", "NC"]
