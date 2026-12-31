"""Settings, login and the publish gate. Publishing itself runs against a real test store
when WOO_TEST_URL, WOO_TEST_USER and WOO_TEST_PASSWORD are set."""
import os

import httpx
import pytest

from tests.test_app import add, client  # noqa: F401  (also sets mock mode)
from app import security, woo

STORE = {"url": "http://localhost:1", "username": "admin", "password": "abcd efgh 1234"}


def approved(client, sku):
    url = f"/api/products/{add(client, sku).json()['id']}"
    client.post(f"{url}/generate")
    client.post(f"{url}/decision", json={"approve": True})
    return url


def test_password_is_masked_and_encrypted(client):
    assert client.put("/api/settings", json=STORE).status_code == 200
    text = client.get("/api/settings").text
    assert "1234" in text and "abcd" not in text
    # A different address must not receive the saved password.
    assert client.put("/api/settings", json={**STORE, "url": "https://other.example", "password": ""}).status_code == 400
    assert client.put("/api/settings", json={**STORE, "url": "http://shop.example"}).status_code == 400


def test_unapproved_product_cannot_be_published(client):
    url = f"/api/products/{add(client, 'P1').json()['id']}"
    client.post(f"{url}/generate")
    assert client.post(f"{url}/publish").status_code == 409
    logs = [p for p in client.get("/api/products").json() if p["sku"] == "P1"][0]["logs"]
    assert logs[-1]["action"] == "PUBLISH_BLOCKED"


def test_store_offline_keeps_product_approved(client):
    client.put("/api/settings", json=STORE)
    url = approved(client, "P2")
    assert client.post(f"{url}/publish").status_code == 502
    p = [p for p in client.get("/api/products").json() if p["sku"] == "P2"][0]
    assert p["status"] == "APPROVED" and p["logs"][-1]["action"] == "PUBLISH_FAILED"


def test_login(client, monkeypatch):
    monkeypatch.setattr(security, "APP_PASSWORD", "a-long-password")
    assert client.get("/api/products").status_code == 401
    assert client.get("/api/health").json()["logged_in"] is False
    assert client.post("/api/login", json={"password": "wrong"}).status_code == 401
    assert client.post("/api/login", json={"password": "a-long-password"}).status_code == 200
    assert client.get("/api/products").status_code == 200


def test_description_is_safe_html():
    out = woo.description_html("Hi <script>", {"colour": "red", "blouse": "not visible"})
    assert "<script>" not in out and "red" in out and "Blouse" not in out


@pytest.mark.skipif(not os.getenv("WOO_TEST_URL"), reason="no test store configured")
def test_real_store(client):
    auth = (os.environ["WOO_TEST_USER"], os.environ["WOO_TEST_PASSWORD"])
    base = os.environ["WOO_TEST_URL"]
    assert client.put("/api/settings", json={"url": base, "username": auth[0], "password": auth[1]}).status_code == 200
    assert "Connected" in client.post("/api/settings/test").json()["message"]

    def get(path, **params):
        return httpx.get(f"{base}/wp-json{path}", auth=auth, params=params).json()

    sku = f"T-{os.urandom(3).hex()}"
    url = approved(client, sku)
    r = client.post(f"{url}/publish")
    assert r.status_code == 200, r.text
    first = get("/wc/v3/products", sku=sku)
    assert len(first) == 1 and first[0]["regular_price"] == "4500.00" and len(first[0]["images"]) == 2

    # Edit -> approve -> publish again must update the same product, not add another.
    client.put(url, json={"title": "Changed & new", "description": "Text", "price": "4600"})
    assert client.post(f"{url}/publish").status_code == 409
    client.post(f"{url}/decision", json={"approve": True})
    assert client.post(f"{url}/publish").json()["logs"][-1]["action"] == "UPDATED_IN_STORE"
    second = get("/wc/v3/products", sku=sku)
    assert len(second) == 1 and second[0]["id"] == first[0]["id"] and second[0]["regular_price"] == "4600.00"
    assert [i["id"] for i in second[0]["images"]] == [i["id"] for i in first[0]["images"]]

    # Deleted in the store -> publishing creates it again.
    httpx.delete(f"{base}/wp-json/wc/v3/products/{first[0]['id']}", auth=auth, params={"force": True})
    client.put(url, json={"title": "Again", "description": "Text", "price": "4600"})
    client.post(f"{url}/decision", json={"approve": True})
    assert client.post(f"{url}/publish").status_code == 200

    # Categories are reused, whatever the capitals or symbols.
    with woo.WooClient(base, *auth) as store:
        assert store.category_id("Silk & Cotton") == store.category_id("silk & cotton")
    names = [c["name"].lower() for c in get("/wc/v3/products/categories", per_page=100)]
    assert names.count("cotton") == 1
