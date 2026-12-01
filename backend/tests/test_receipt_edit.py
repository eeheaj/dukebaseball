import pytest
from fastapi.testclient import TestClient

from app.api import receipts as receipts_api
from app.config import get_settings
from app.main import app
from tests.conftest import make_settings

RID = "00000000-0000-4000-8000-000000000001"
PID = "00000000-0000-4000-8000-0000000000aa"


class FakeRepo:
    def __init__(self):
        self.rows = {
            RID: {
                "id": RID, "partnership_id": None, "vendor": "Bul City Burgr", "purchase_date": "2026-10-14",
                "amount": 38.41, "units": None, "event": None, "line_items": [],
                "image_path": "2026-10/a.jpg", "logged_by": None,
            }
        }

    def get(self, receipt_id):
        return self.rows.get(receipt_id)

    def update(self, receipt_id, data):
        if receipt_id not in self.rows:
            return None
        self.rows[receipt_id] = {**self.rows[receipt_id], **data}
        return self.rows[receipt_id]


@pytest.fixture
def api():
    repo = FakeRepo()
    app.dependency_overrides[get_settings] = lambda: make_settings(DEV_NO_AUTH=True)
    app.dependency_overrides[receipts_api.get_receipt_repo] = lambda: repo
    yield TestClient(app), repo
    app.dependency_overrides.clear()


EDIT = {
    "partnership_id": PID, "vendor": "Bull City Burger", "purchase_date": "2026-10-15", "amount": 40.0,
    "units": None, "event": "Team dinner", "line_items": [{"description": "Burger", "amount": 12.5}],
}


def test_get_receipt(api):
    client, _ = api
    r = client.get(f"/api/receipts/{RID}")
    assert r.status_code == 200 and r.json()["vendor"] == "Bul City Burgr"


def test_update_receipt_keeps_photo(api):
    client, repo = api
    r = client.put(f"/api/receipts/{RID}", json={**EDIT, "image_path": "elsewhere.jpg"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["vendor"] == "Bull City Burger" and body["amount"] == 40.0 and body["partnership_id"] == PID
    assert body["event"] == "Team dinner" and body["line_items"][0]["description"] == "Burger"
    assert repo.rows[RID]["image_path"] == "2026-10/a.jpg"  # can't be changed through edit


def test_update_validates(api):
    client, _ = api
    assert client.put(f"/api/receipts/{RID}", json={**EDIT, "amount": "lots"}).status_code == 422


def test_unknown_receipt_is_404(api):
    client, _ = api
    other = "00000000-0000-4000-8000-000000000009"
    assert client.get(f"/api/receipts/{other}").status_code == 404
    assert client.put(f"/api/receipts/{other}", json=EDIT).status_code == 404


def test_edit_requires_sign_in_when_auth_is_on(api):
    client, _ = api
    app.dependency_overrides[get_settings] = lambda: make_settings(DEV_NO_AUTH=False)
    assert client.put(f"/api/receipts/{RID}", json=EDIT).status_code == 401
