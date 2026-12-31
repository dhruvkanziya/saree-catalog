"""Run with:  venv\\Scripts\\python -m pytest"""
import asyncio
import io
import json
import os
import tempfile

os.environ["AI_MODE"] = "mock"
os.environ["DATA_DIR"] = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = ""

import pytest
from fastapi.testclient import TestClient
from google.adk.models import BaseLlm, LlmResponse
from google.genai import types
from PIL import Image

from app import agent, images
from app.main import app


def photo():
    out = io.BytesIO()
    Image.new("RGB", (300, 400), "crimson").save(out, "JPEG")
    return out.getvalue()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def add(client, sku, count=1, price="4500"):
    files = [("photos", (f"{i}.jpg", photo(), "image/jpeg")) for i in range(count)]
    return client.post("/api/products", data={"sku": sku, "category": "Cotton", "price": price}, files=files)


def test_full_flow(client):
    pid = add(client, "A1", 2).json()["id"]
    url = f"/api/products/{pid}"
    assert client.post(f"{url}/decision", json={"approve": True}).status_code == 409  # not generated yet

    p = client.post(f"{url}/generate").json()
    assert p["status"] == "NEEDS_REVIEW"
    assert [i["kind"] for i in p["images"]] == ["raw", "raw", "studio", "on_model"]
    assert client.get(p["images"][2]["url"]).headers["content-type"] == "image/jpeg"

    assert client.post(f"{url}/decision", json={"approve": True}).json()["status"] == "APPROVED"
    edited = client.put(url, json={"title": "New", "description": "Text", "price": "4600"}).json()
    assert edited["status"] == "NEEDS_REVIEW"  # an edit needs a fresh approval

    old = {i["kind"]: i["id"] for i in edited["images"]}
    again = client.post(f"{url}/images/studio/regenerate", json={"note": "brighter"}).json()
    new = {i["kind"]: i["id"] for i in again["images"]}
    assert new["studio"] != old["studio"] and new["on_model"] == old["on_model"]
    assert len(again["images"]) == 4


def test_cannot_approve_without_title(client):
    url = f"/api/products/{add(client, 'B1').json()['id']}"
    client.post(f"{url}/generate")
    client.put(url, json={"title": " ", "description": "x", "price": "10"})
    assert client.post(f"{url}/decision", json={"approve": True}).status_code == 409
    logs = [p for p in client.get("/api/products").json() if p["sku"] == "B1"][0]["logs"]
    assert logs[-1]["action"] == "APPROVAL_BLOCKED"


def test_bad_uploads(client):
    assert add(client, "C1", 5).status_code == 400
    assert add(client, "C2", price="0").status_code == 422
    assert add(client, "C3").status_code == 201
    assert add(client, "C3").status_code == 409
    r = client.post("/api/products", data={"sku": "C4", "category": "x", "price": "5"},
                    files=[("photos", ("a.jpg", b"not a photo", "image/jpeg"))])
    assert r.status_code == 400


def test_ai_failure_is_recorded(client, monkeypatch):
    def broken(*args):
        raise RuntimeError("quota exceeded")
    monkeypatch.setattr(images, "make_image", broken)
    url = f"/api/products/{add(client, 'D1').json()['id']}"
    p = client.post(f"{url}/generate").json()
    assert p["status"] == "FAILED" and "quota" in p["error"]


class FakeLlm(BaseLlm):
    """Stands in for Gemini so the real ADK workflow can be tested for free."""
    async def generate_content_async(self, llm_request, stream=False):
        SEEN.append(llm_request)
        answer = (
            {"colour": "red", "fabric": "cotton-look", "border": "gold", "motifs": "peacock", "blouse": "not visible"}
            if len(SEEN) == 1 else {"title": "Red Saree", "description": "A red saree."}
        )
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text=json.dumps(answer))]))


SEEN = []


def test_adk_workflow_runs_both_steps():
    result = asyncio.run(agent.describe([photo()], "Cotton", model=FakeLlm(model="fake")))
    assert result["facts"]["motifs"] == "peacock"
    assert result["copy"]["title"] == "Red Saree"
    first, second = (str(r.contents) for r in SEEN)
    assert "image/jpeg" in first
    assert 'category "Cotton"' in str(SEEN[1].config.system_instruction)
    assert "peacock" in second          # step 2 receives step 1's facts
    assert "image/jpeg" not in second   # ...but not the photos


def test_try_again_continues_where_it_stopped(client, monkeypatch):
    made = []
    real = images.make_image

    def second_fails_once(kind, photos, note=""):
        made.append(kind)
        if made == ["studio", "on_model"]:
            raise RuntimeError("no image")
        return real(kind, photos, note)
    monkeypatch.setattr(images, "make_image", second_fails_once)
    url = f"/api/products/{add(client, 'E1').json()['id']}"
    assert client.post(f"{url}/generate").json()["status"] == "FAILED"
    assert client.post(f"{url}/generate").json()["status"] == "NEEDS_REVIEW"
    assert made == ["studio", "on_model", "on_model"]  # studio was not made twice


def test_missing_image_is_retried_and_explained(monkeypatch):
    calls = []

    class FakeClient:
        def __init__(self):
            self.models = self

        def generate_content(self, **kwargs):
            calls.append(1)
            return types.GenerateContentResponse(candidates=[types.Candidate(
                finish_reason="IMAGE_SAFETY", content=types.Content(parts=[types.Part(text="I cannot")]))])
    monkeypatch.setattr(images, "AI_MODE", "gemini")
    monkeypatch.setattr(images.genai, "Client", FakeClient)
    with pytest.raises(RuntimeError, match="IMAGE_SAFETY.*I cannot"):
        images.make_image("on_model", [photo()])
    assert len(calls) == 2
