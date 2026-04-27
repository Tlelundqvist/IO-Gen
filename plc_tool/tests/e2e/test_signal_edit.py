import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e


def test_signal_edit_persists_after_reload(page, app_url, seed_project):
    data = seed_project(project_name="Edit Project", signal_name="DI_Start")

    page.goto(app_url)
    page.get_by_role("button", name=data["project_name"], exact=True).click()
    page.get_by_role("button", name="DI_Start", exact=True).click()
    name_input = page.locator('input[data-edit$=":name"]')
    name_input.fill("DI_Start_Renamed")
    name_input.press("Enter")

    expect(page.get_by_role("button", name="DI_Start_Renamed", exact=True)).to_be_visible()

    page.reload()
    page.get_by_role("button", name=data["project_name"], exact=True).click()
    expect(page.get_by_role("button", name="DI_Start_Renamed", exact=True)).to_be_visible()

    page.get_by_role("button", name="History", exact=True).click()
    history_panel = page.locator("aside").last
    expect(history_panel.get_by_text("Project history", exact=True)).to_be_visible()
    expect(history_panel.get_by_text("DI_Start_Renamed", exact=True)).to_be_visible()
