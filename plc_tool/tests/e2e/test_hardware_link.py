import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e


def test_hardware_can_create_and_link_signal(page, app_url, seed_project):
    data = seed_project(project_name="Hardware Project", include_signal=False, include_card=True)

    page.goto(app_url)
    page.get_by_role("button", name=data["project_name"], exact=True).click()
    page.get_by_role("button", name="PLC + IO", exact=True).click()

    expect(page.get_by_text("Configured PLC + IO", exact=True)).to_be_visible()
    page.get_by_test_id(f"rack-card-{data['card_id']}").click()
    draft_input = page.get_by_test_id(f"draft-signal-name-{data['card_id']}-0")
    draft_input.fill("DI_Linked_00")
    page.get_by_test_id(f"create-signal-{data['card_id']}-0").click()

    expect(page.get_by_test_id(f"assigned-signal-{data['card_id']}-0")).to_have_text("DI_Linked_00")
