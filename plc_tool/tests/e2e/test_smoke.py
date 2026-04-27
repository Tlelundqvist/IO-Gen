import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e


def test_smoke_loads_project_and_signals(page, app_url, seed_project):
    data = seed_project()

    page.goto(app_url)
    page.get_by_role("button", name=data["project_name"], exact=True).click()

    expect(page.get_by_text(data["signal_name"], exact=True)).to_be_visible()
    expect(page.get_by_role("heading", name="All signals", exact=True)).to_be_visible()
