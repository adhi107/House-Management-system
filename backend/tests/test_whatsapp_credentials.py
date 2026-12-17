"""Organization credential onboarding, rotation, and compatibility tests."""
from base64 import urlsafe_b64encode
from uuid import uuid4

from bson import ObjectId
import httpx
from pydantic import SecretStr
import pytest

from app.config.settings import settings
from app.core.security import create_access_token
from app.database.connection import get_db
from app.services import whatsapp_credentials
from tests.test_multitenancy import client
from tests.test_whatsapp import config as delivery_config
from tests.test_whatsapp import record_payment, scenario, setup_db
from app.services.whatsapp_delivery import process_delivery
from app.services.whatsapp_events import drain_intents
from app.utils.helpers import utcnow


@pytest.fixture
async def organization_admin(monkeypatch):
    """Provision an isolated Super Admin account and clean up created test records."""
    db = get_db()
    admin_id = ObjectId()
    unique = uuid4().hex[:10]
    await db.users.insert_one({
        "_id": admin_id,
        "username": f"superadmin-{unique}",
        "email": f"superadmin-{unique}@example.com",
        "role": "super_admin",
        "is_active": True,
    })
    headers = {"Authorization": f"Bearer {create_access_token({'sub': str(admin_id)})}"}
    monkeypatch.setattr(settings, "WHATSAPP_MASTER_KEY", SecretStr(urlsafe_b64encode(bytes(range(32))).decode()))
    code = "KEYTEST-" + uuid4().hex[:10].upper()
    try:
        yield db, headers, code
    finally:
        async for org in db.organizations.find({"organization_code": {"$in": [code, code + "-2"]}}):
            identifier = str(org["_id"])
            await db.whatsapp_integrations.delete_one({"_id": identifier})
            await db.audit_logs.delete_many({"organization_id": identifier})
            await db.organizations.delete_one({"_id": org["_id"]})
        await db.users.delete_one({"_id": admin_id})


def fake_status(monkeypatch, replies):
    calls = []

    def handle(request):
        assert request.method == "GET" and request.url.path == "/api/v1/integrations/status"
        tenant = request.url.params["external_tenant_id"]
        key = request.headers["Authorization"].removeprefix("Bearer ")
        calls.append((tenant, key))
        reply = replies[(tenant, key)]
        if isinstance(reply, int):
            return httpx.Response(reply, json={"success": False, "error": {"message": "provider-only details"}})
        return httpx.Response(200, json={
            "success": True, "available": True, "whatsapp_enabled": True, "whatsapp_configured": True,
            "external_tenant_id": tenant, **reply,
        })

    monkeypatch.setattr(whatsapp_credentials, "platform_http", lambda: httpx.AsyncClient(
        base_url=settings.WHATSAPP_API_BASE_URL, transport=httpx.MockTransport(handle),
    ))
    return calls


async def create_org(client, headers, code, *, enabled=False, key=None):
    data = {"name": "Credential test", "organization_code": code.lower(), "settings": {"feature_whatsapp": enabled}}
    if key is not None:
        data["whatsapp_api_key"] = key
    return await client.post("/api/v1/super-admin/organizations", headers=headers, json=data)


async def test_create_checks_client_code_and_stores_only_ciphertext(client, organization_admin, monkeypatch):
    db, admin, code = organization_admin
    first, second = "fixture-secret-one", "fixture-secret-two"
    calls = fake_status(monkeypatch, {(code, first): {}, (code + "-2", second): {}})

    for client_code, key in ((code, first), (code + "-2", second)):
        response = await create_org(client, admin, client_code, enabled=True, key=key)
        assert response.status_code == 200, response.text
        org_id = response.json()["data"]["id"]
        mapping = await db.whatsapp_integrations.find_one({"_id": org_id})
        assert mapping["external_tenant_id"] == client_code
        assert mapping["verified"] is False and "credential_ref" not in mapping
        assert key not in str(mapping)
        assert whatsapp_credentials.resolve_credential(mapping) == key
        assert whatsapp_credentials.resolve_credential({**mapping, "_id": str(ObjectId())}) is None
        org = await db.organizations.find_one({"_id": ObjectId(org_id)})
        assert org["settings"]["feature_whatsapp"] is True
        assert key not in str(org)
        info = await client.get(f"/api/v1/super-admin/organizations/{org_id}", headers=admin)
        credentials = await client.get(f"/api/v1/super-admin/organizations/{org_id}/whatsapp", headers=admin)
        assert info.json()["data"]["whatsapp_key_configured"] is True
        assert all(key not in item.text and mapping["encrypted_api_key"] not in item.text for item in (info, credentials))
        audit = await db.audit_logs.find({"organization_id": org_id}).to_list(None)
        assert key not in str(audit) and mapping["encrypted_api_key"] not in str(audit)

    listing = await client.get("/api/v1/super-admin/organizations", headers=admin, params={"search": code})
    assert len(listing.json()["data"]) == 2
    assert all(org["whatsapp_key_configured"] for org in listing.json()["data"])
    assert calls == [(code, first), (code + "-2", second)]


@pytest.mark.parametrize("reply, message", [
    (401, "rejected"),
    (403, "cannot access this Client Code"),
    (404, "cannot access this Client Code"),
    ({"external_tenant_id": "OTHER-TENANT"}, "different Client Code"),
    ({"whatsapp_configured": False}, "unavailable or unconfigured"),
])
async def test_invalid_key_or_wrong_tenant_cannot_enable_org(client, organization_admin, monkeypatch, reply, message):
    db, admin, code = organization_admin
    fake_status(monkeypatch, {(code, "test-rejected-key"): reply})
    response = await create_org(client, admin, code, enabled=True, key="test-rejected-key")
    assert response.status_code == 422 and message in response.text
    assert "test-rejected-key" not in response.text and "provider-only details" not in response.text
    assert not await db.organizations.find_one({"organization_code": code})
    assert not await db.whatsapp_integrations.find_one({"external_tenant_id": code})


async def test_create_disabled_needs_no_key_and_required_key_is_not_echoed(client, organization_admin, monkeypatch):
    db, admin, code = organization_admin
    calls = fake_status(monkeypatch, {})
    missing = await create_org(client, admin, code, enabled=True)
    assert missing.status_code == 422
    invalid = await create_org(client, admin, code, enabled=True, key={"key": "should-not-be-echoed"})
    assert invalid.status_code == 422 and "should-not-be-echoed" not in invalid.text
    created = await create_org(client, admin, code)
    assert created.status_code == 200
    org_id = created.json()["data"]["id"]
    assert not await db.whatsapp_integrations.find_one({"_id": org_id})
    update = await client.put(f"/api/v1/super-admin/organizations/{org_id}", headers=admin, json={
        "settings": {"feature_whatsapp": True},
    })
    assert update.status_code == 422 and not calls


async def test_edit_preserves_key_on_unrelated_save_disable_and_rotates_only_after_validation(client, organization_admin, monkeypatch):
    db, admin, code = organization_admin
    old, new, bad = "fixture-original", "fixture-replacement", "fixture-invalid"
    replies = {(code, old): {}, (code, new): {}, (code, bad): 401}
    calls = fake_status(monkeypatch, replies)
    created = await create_org(client, admin, code, enabled=True, key=old)
    org_id = created.json()["data"]["id"]
    path = f"/api/v1/super-admin/organizations/{org_id}"
    existing = await db.whatsapp_integrations.find_one({"_id": org_id})
    await db.whatsapp_integrations.update_one({"_id": org_id}, {"$set": {
        "events": {"rent.reminder.follow_up": "rent.follow_up"}, "verified": True, "verified_at": utcnow(),
    }})
    unchanged = await client.put(path, headers=admin, json={
        "name": "New organization name", "settings": {
            "feature_whatsapp": True, "whatsapp_rent_notifications": {"overdue": {"days": 4}},
        },
    })
    assert unchanged.status_code == 200 and calls == [(code, old)]
    failure = await client.put(path, headers=admin, json={"whatsapp_api_key": bad, "name": "Do not apply"})
    assert failure.status_code == 422
    mapping = await db.whatsapp_integrations.find_one({"_id": org_id})
    assert mapping["encrypted_api_key"] == existing["encrypted_api_key"] and mapping["verified"] is True
    assert (await db.organizations.find_one({"_id": ObjectId(org_id)}))["name"] == "New organization name"

    disabled = await client.put(path, headers=admin, json={"settings": {"feature_whatsapp": False}})
    assert disabled.status_code == 200 and calls == [(code, old), (code, bad)]
    assert (await db.whatsapp_integrations.find_one({"_id": org_id}))["encrypted_api_key"] == existing["encrypted_api_key"]
    enabled = await client.put(path, headers=admin, json={"settings": {"feature_whatsapp": True}})
    assert enabled.status_code == 200 and calls[-1] == (code, old)

    rotated = await client.put(path, headers=admin, json={"whatsapp_api_key": new})
    assert rotated.status_code == 200
    mapping = await db.whatsapp_integrations.find_one({"_id": org_id})
    assert mapping["encrypted_api_key"] != existing["encrypted_api_key"]
    assert whatsapp_credentials.resolve_credential(mapping) == new and not mapping["verified"]
    assert mapping["events"] == {"rent.reminder.follow_up": "rent.follow_up"} and "verified_at" not in mapping
    settings_document = (await db.organizations.find_one({"_id": ObjectId(org_id)}))["settings"]
    assert settings_document["whatsapp_rent_notifications"]["overdue"]["days"] == 4

    event_only = await client.put(path + "/whatsapp", headers=admin, json={"events": {"rent.reminder.overdue": "rent.overdue"}})
    assert event_only.status_code == 200
    overwrite = await client.put(path + "/whatsapp", headers=admin, json={
        "external_tenant_id": "OTHER-TENANT", "credential_ref": "WHATSAPP_CREDENTIAL_OTHER",
    })
    assert overwrite.status_code == 422
    assert whatsapp_credentials.resolve_credential(await db.whatsapp_integrations.find_one({"_id": org_id})) == new


async def test_legacy_environment_key_uses_existing_mapping_without_reentry(client, organization_admin, monkeypatch):
    db, admin, code = organization_admin
    org = await create_org(client, admin, code)
    org_id = org.json()["data"]["id"]
    legacy_tenant = "legacy-" + code
    legacy_reference = "WHATSAPP_CREDENTIAL_TEST_LEGACY"
    monkeypatch.setenv(legacy_reference, "legacy-test-key")
    calls = fake_status(monkeypatch, {(legacy_tenant, "legacy-test-key"): {}})
    await db.whatsapp_integrations.insert_one({
        "_id": org_id, "external_tenant_id": legacy_tenant, "credential_ref": legacy_reference, "events": {},
    })
    path = f"/api/v1/super-admin/organizations/{org_id}"
    assert (await client.get(path, headers=admin)).json()["data"]["whatsapp_key_configured"] is True
    assert (await client.put(path, headers=admin, json={"settings": {"feature_whatsapp": True}})).status_code == 200
    assert calls == [(legacy_tenant, "legacy-test-key")]
    assert "encrypted_api_key" not in await db.whatsapp_integrations.find_one({"_id": org_id})


async def test_encrypted_credential_is_inherited_but_delivery_checks_global_and_org_flags(client, scenario, monkeypatch):
    s = scenario
    monkeypatch.setattr(settings, "WHATSAPP_MASTER_KEY", SecretStr(urlsafe_b64encode(bytes(range(32))).decode()))
    external_code = (await s.db.organizations.find_one({"_id": s.org}))["organization_code"]
    fake_status(monkeypatch, {(external_code, "key-for-both-properties"): {}})
    path = f"/api/v1/super-admin/organizations/{s.org}"
    admin = {"Authorization": f"Bearer {create_access_token({'sub': str(s.admin)})}"}
    assert (await client.put(path, headers=admin, json={"whatsapp_api_key": "key-for-both-properties"})).status_code == 200
    await s.db.whatsapp_integrations.update_one(
        {"_id": s.org_id}, {"$set": {"verified": True, "verified_at": utcnow()}},
    )
    await record_payment(client, s)
    await drain_intents(s.db)
    seen = []

    def outbound(request):
        seen.append(request.headers["Authorization"])
        return httpx.Response(202, json={"success": True, "request_id": "verified-test"})

    from app.services.whatsapp_client import WhatsAppClient
    async with httpx.AsyncClient(base_url=settings.WHATSAPP_API_BASE_URL, transport=httpx.MockTransport(outbound)) as http:
        bot = WhatsAppClient(http)
        assert not await process_delivery(s.db, delivery_config(False), bot, utcnow())
        assert not seen
        assert await process_delivery(s.db, delivery_config(), bot, utcnow())
        assert seen == ["Bearer key-for-both-properties"]
        assert (await client.put(path, headers=admin, json={"settings": {"feature_whatsapp": False}})).status_code == 200
        await record_payment(client, s, amount=1000)
        await drain_intents(s.db)
        assert await process_delivery(s.db, delivery_config(), bot, utcnow())
        assert len(seen) == 1
        status = await s.db.whatsapp_outbox.find_one({"organization_id": s.org_id, "state": "suppressed"})
        assert status["reason"] == "organization_disabled"
    assert (await s.db.properties.find_one({"_id": s.property_b}))["whatsapp_enabled"] is False
