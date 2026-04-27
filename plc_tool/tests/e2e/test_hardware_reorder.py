import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e


def test_hardware_cards_can_be_reordered_by_dragging(page, app_url, api_client):
    project = api_client.post("/api/projects/", json={"name": "Drag Project", "notes": ""}).json()
    block = api_client.post(
        f"/api/gvl/projects/{project['id']}/gvl",
        json={"name": "GVL_IO", "gvl_type": "IO", "notes": ""},
    ).json()
    signal_a = api_client.post(
        f"/api/gvl/gvl/{block['id']}/signals",
        json={"name": "DI_A", "signal_type": "DI", "plc_data_type": "BOOL"},
    ).json()
    signal_b = api_client.post(
        f"/api/gvl/gvl/{block['id']}/signals",
        json={"name": "DI_B", "signal_type": "DI", "plc_data_type": "BOOL"},
    ).json()
    card_a = api_client.post(
        f"/api/hardware/gvl/{block['id']}/cards",
        json={"io_name": "A01", "card_type": "750-430", "slot": 0, "channel_count": 8, "signal_type": "DI"},
    ).json()
    card_b = api_client.post(
        f"/api/hardware/gvl/{block['id']}/cards",
        json={"io_name": "A02", "card_type": "750-430", "slot": 1, "channel_count": 8, "signal_type": "DI"},
    ).json()
    api_client.post(f"/api/hardware/cards/{card_a['id']}/assignments", json={"channel_index": 0, "signal_id": signal_a["id"]})
    api_client.post(f"/api/hardware/cards/{card_b['id']}/assignments", json={"channel_index": 0, "signal_id": signal_b["id"]})

    page.goto(app_url)
    page.get_by_role("button", name=project["name"], exact=True).click()
    page.get_by_role("button", name="GVL_IO", exact=True).click()
    page.get_by_role("button", name="PLC + IO", exact=True).click()

    source = page.get_by_test_id(f"rack-card-{card_b['id']}")
    target = page.get_by_test_id(f"rack-card-{card_a['id']}")
    source.drag_to(target)

    expect(source).to_be_visible()

    cards = api_client.get(f"/api/hardware/gvl/{block['id']}/cards").json()
    assert [(card["id"], card["slot"], card["io_name"]) for card in cards] == [
        (card_b["id"], 0, "A01"),
        (card_a["id"], 1, "A02"),
    ]
    signals = {signal["name"]: signal for signal in api_client.get(f"/api/gvl/gvl/{block['id']}/signals").json()}
    assert signals["DI_B"]["address"] == "%IX2.0"
    assert signals["DI_B"]["io_card_identifier"] == "A01"
    assert signals["DI_A"]["address"] == "%IX3.0"
    assert signals["DI_A"]["io_card_identifier"] == "A02"
