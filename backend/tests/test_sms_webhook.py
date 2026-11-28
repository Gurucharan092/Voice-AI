"""SMS gateway webhook: Android forwarder app -> /api/sms/webhook -> ER board."""

import pytest
from fastapi.testclient import TestClient

from app import sms_gateway
from app.config import get_settings
from app.main import app

TOKEN = "test-secret-123"
PACKET = "GH1|M48|CHEST_PAIN_30M|BP90/60|HR118|SPO94|ASPIRIN|ESI1|ETA7M"
ER_AUTH = {"Authorization": "Bearer er-test-token"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("SMS_WEBHOOK_TOKEN", TOKEN)
    get_settings.cache_clear()
    sms_gateway._recent.clear()
    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


def test_webhook_off_without_token_setting(monkeypatch):
    monkeypatch.setenv("SMS_WEBHOOK_TOKEN", "")
    get_settings.cache_clear()
    with TestClient(app) as c:
        assert c.post("/api/sms/webhook?token=x", json={"text": PACKET}).status_code == 503


def test_wrong_or_missing_token_is_refused(client):
    assert client.post("/api/sms/webhook", json={"text": PACKET}).status_code == 401
    assert client.post("/api/sms/webhook?token=nope", json={"text": PACKET}).status_code == 401
    assert client.get(f"/api/sms/webhook?token={TOKEN}").json()["ok"] is True


@pytest.mark.parametrize(
    "kwargs",
    [
        {"json": {"from": "+919876543210", "text": PACKET, "sentStamp": 1}},     # SMS to URL Forwarder default
        {"json": {"data": {"message": {"body": PACKET}}}},                      # nested
        {"data": {"from": "+919876543210", "message": PACKET}},                 # form fields
        {"content": PACKET, "headers": {"content-type": "text/plain"}},         # plain text
    ],
)
def test_packet_found_in_common_forwarder_formats(client, kwargs):
    r = client.post(f"/api/sms/webhook?token={TOKEN}", **kwargs)
    assert r.status_code == 200
    body = r.json()
    assert body.get("created") is True, body
    case = client.get(f"/api/cases/{body['case_id']}", headers=ER_AUTH).json()
    assert case["via_sms"] is True
    assert case["atmist"]["vitals"]["sbp"] == 90


def test_token_in_header_also_works(client):
    r = client.post("/api/sms/webhook", json={"text": PACKET}, headers={"x-webhook-token": TOKEN})
    assert r.json()["created"] is True


def test_ordinary_sms_is_ignored_with_200(client):
    r = client.post(f"/api/sms/webhook?token={TOKEN}", json={"from": "VK-HDFCBK", "text": "Your OTP is 482913"})
    assert r.status_code == 200
    assert r.json()["ignored"] is True
    assert client.get("/api/cases", headers=ER_AUTH).json() == []


def test_retry_of_same_sms_is_processed_once(client):
    first = client.post(f"/api/sms/webhook?token={TOKEN}", json={"text": PACKET}).json()
    again = client.post(f"/api/sms/webhook?token={TOKEN}", json={"text": PACKET}).json()
    assert first["created"] is True
    assert again["ignored"] is True and "duplicate" in again["reason"]
    assert len(client.get("/api/cases", headers=ER_AUTH).json()) == 1


def test_packet_with_case_id_updates_existing_case(client):
    created = client.post(f"/api/sms/webhook?token={TOKEN}", json={"text": PACKET}).json()
    ref = "#" + created["case_id"].removeprefix("GH-")
    update = client.post(
        f"/api/sms/webhook?token={TOKEN}",
        json={"text": f"GH1|M48|CHEST_PAIN_30M|BP76/50|HR124|ESI1|ETA4M|{ref}"},
    ).json()
    assert update["created"] is False and update["case_id"] == created["case_id"]
    case = client.get(f"/api/cases/{created['case_id']}", headers=ER_AUTH).json()
    assert case["atmist"]["vitals"]["sbp"] == 76
    assert case["timeline"][-1]["source"] == "sms"


def test_packet_split_across_lines_is_rejoined():
    texts, sender = sms_gateway.parse_body(
        b'{"from":"+919876543210","text":"GH1|M48|CHEST_PAIN_30M|BP90/60|HR118|\\nSPO94|ESI1|ETA7M"}',
        "application/json",
    )
    assert sms_gateway.find_packet(texts) == PACKET.replace("|ASPIRIN", "")
    assert sms_gateway.mask_sender(sender) == "…3210"


def test_webhook_broadcasts_to_er_board(client):
    with client.websocket_connect("/ws/er", subprotocols=["bearer", "er-test-token"]) as ws:
        client.post(f"/api/sms/webhook?token={TOKEN}", json={"text": PACKET})
        msg = ws.receive_json()
    assert msg["event"] == "case.created"
    assert msg["data"]["via_sms"] is True
