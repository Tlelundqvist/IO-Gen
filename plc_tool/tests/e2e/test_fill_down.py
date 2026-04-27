import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e


def test_fill_down_copies_first_value_and_persists(page, app_url, api_client, seed_project):
    data = seed_project(project_name="Fill Project", signal_name="DI_First")
    second = api_client.post(
        f"/api/gvl/gvl/{data['gvl_id']}/signals",
        json={"name": "DI_Second", "signal_type": "DI", "plc_data_type": "BOOL"},
    )
    assert second.status_code == 201
    second_id = second.json()["id"]

    page.goto(app_url)
    page.get_by_role("button", name=data["project_name"], exact=True).click()
    page.get_by_role("button", name=data["gvl_name"], exact=True).click()

    first_row = page.locator("tbody tr").filter(has=page.get_by_role("button", name="DI_First", exact=True))
    second_row = page.locator("tbody tr").filter(has=page.get_by_role("button", name="DI_Second", exact=True))

    first_row.locator('button[data-fill-field="system"]').click()
    system_input = page.locator(f'input[data-edit="{data["signal_id"]}:system"]')
    system_input.fill("SYS_MAIN")
    system_input.press("Enter")
    expect(first_row.locator('button[data-fill-field="system"]')).to_have_text("SYS_MAIN")

    page.get_by_test_id(f"select-signal-{data['signal_id']}").click()
    page.get_by_test_id(f"select-signal-{second_id}").click()
    expect(page.get_by_text("2 selected", exact=True).first).to_be_visible()
    page.get_by_test_id("fill-field-select").select_option("system")
    page.get_by_test_id("fill-down-button").click()

    expect(second_row.locator('button[data-fill-field="system"]')).to_have_text("SYS_MAIN")

    page.reload()
    page.get_by_role("button", name=data["project_name"], exact=True).click()
    page.get_by_role("button", name=data["gvl_name"], exact=True).click()
    second_row = page.locator("tbody tr").filter(has=page.get_by_role("button", name="DI_Second", exact=True))
    expect(second_row.locator('button[data-fill-field="system"]')).to_have_text("SYS_MAIN")
