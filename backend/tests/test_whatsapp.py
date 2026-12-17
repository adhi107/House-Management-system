import asyncio
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace
from uuid import uuid4

from bson import ObjectId
import httpx
import pytest

from app.config.settings import settings
from app.core.security import create_access_token
from app.database.connection import close_db, connect_db, get_db
from app.services.whatsapp_client import PLATFORM_BASE_URL, WhatsAppClient
from app.services.whatsapp_delivery import process_delivery, track_delivery
from app.services.whatsapp_events import PENDING, drain_intents, enqueue, intent, schedule_daily
from app.utils.helpers import utcnow
from tests.test_multitenancy import client

WHATSAPP_TEST_DATABASE = "propertyhub_whatsapp_test"


@pytest.fixture(autouse=True)
async def setup_db(monkeypatch):
    """Run WhatsApp tests against an isolated test database with clean outbox state."""
    monkeypatch.setattr(settings, "MONGODB_DATABASE", WHATSAPP_TEST_DATABASE)
    await connect_db()
    database = get_db()
    assert database.name == WHATSAPP_TEST_DATABASE
    await database.whatsapp_outbox.delete_many({})
    try:
        yield
    finally:
        await database.whatsapp_outbox.delete_many({})
        await close_db()


def headers(user_id):
    return {"Authorization": f"Bearer {create_access_token({'sub': str(user_id)})}"}


def config(enabled=True):
    return SimpleNamespace(
        WHATSAPP_DELIVERY_ENABLED=enabled, WHATSAPP_SEND_HOUR=9,
    )


@pytest.fixture
async def scenario(monkeypatch):
    db = get_db()
    org, property_a, property_b, unit_a, unit_b, resident, owner, account, invoice, admin = (
        ObjectId() for _ in range(10)
    )
    org_id = str(org)
    unique = uuid4().hex.upper()
    ref = f"WHATSAPP_CREDENTIAL_TEST_{unique}"
    monkeypatch.setenv(ref, "fixture-secret")
    now = utcnow()
    await db.organizations.insert_one({
        "_id": org, "name": "Rental test", "organization_code": unique, "status": "active", "owner_user_id": str(owner),
        "settings": {"feature_whatsapp": True, "rent_grace_period_days": 5},
    })
    await db.users.insert_many([
        {"_id": owner, "organization_id": org_id, "email": f"owner-{unique}@example.com", "role": "owner",
         "phone": "+919100000001"},
        {"_id": account, "organization_id": org_id, "email": f"resident-{unique}@example.com", "role": "tenant"},
        {"_id": admin, "organization_id": org_id, "email": f"admin-{unique}@example.com", "role": "super_admin"},
    ])
    await db.properties.insert_many([
        {"_id": property_a, "organization_id": org_id, "name": "Apartment", "whatsapp_enabled": True},
        {"_id": property_b, "organization_id": org_id, "name": "Hostel", "whatsapp_enabled": False},
    ])
    await db.units.insert_many([
        {"_id": unit_a, "organization_id": org_id, "property_id": str(property_a), "unit_number": "204"},
        {"_id": unit_b, "organization_id": org_id, "property_id": str(property_b), "unit_number": "B-2"},
    ])
    await db.tenants.insert_one({
        "_id": resident, "organization_id": org_id, "full_name": "Asha", "user_id": str(account), "phone": "9100000002",
    })
    await db.whatsapp_recipients.insert_many([
        {"organization_id": org_id, "role": "tenant", "recipient_id": str(resident),
         "phone": "+919100000002", "enabled": True},
        {"organization_id": org_id, "role": "owner", "recipient_id": str(owner),
         "phone": "+919100000001", "enabled": True},
    ])
    await db.whatsapp_integrations.insert_one({
        "_id": org_id, "external_tenant_id": unique, "credential_ref": ref,
        "verified": True, "verified_at": now - timedelta(days=1), "events": {
            "rent.payment.confirmed": "platform.payment",
            "rent.payment.review_required": "platform.review",
            "rent.payment.not_verified": "platform.reject",
            "rent.reminder.due_today": "platform.due",
            "announcement.published": "platform.notice",
        },
    })
    await db.rent_invoices.insert_one({
        "_id": invoice, "organization_id": org_id, "tenant_id": str(resident), "unit_id": str(unit_a),
        "property_id": str(property_a), "invoice_number": "INV-WA", "billing_month": "2026-12",
        "due_date": "2026-12-10", "total_amount": 8000, "paid_amount": 0, "pending_amount": 8000,
        "status": "pending", "created_at": now,
    })
    try:
        yield SimpleNamespace(
            db=db, org=org, org_id=org_id, property_a=property_a, property_b=property_b,
            unit_a=unit_a, unit_b=unit_b, resident=resident, account=account, owner=owner, admin=admin,
            invoice=invoice, external=unique, ref=ref,
        )
    finally:
        for collection in ("users", "properties", "units", "tenants", "tenant_assignments", "rent_invoices",
                           "payments", "notifications", "whatsapp_outbox", "whatsapp_recipients", "announcements",
                           "maintenance_requests", "rental_agreements"):
            await db[collection].delete_many({"organization_id": org_id})
        await db.whatsapp_integrations.delete_one({"_id": org_id})
        await db.organizations.delete_one({"_id": org})


async def record_payment(client, s, amount=3000):
    response = await client.post("/api/v1/rent/payments", headers=headers(s.owner), json={
        "invoice_id": str(s.invoice), "amount": amount, "payment_method": "cash",
    })
    assert response.status_code == 201, response.text
    return response.json()["data"]


def accepted():
    return httpx.Response(202, json={"success": True, "request_id": "req_fixture", "status": "queued"})


async def test_partial_payment_publisher_idempotency_retry_and_tracking(client, scenario):
    s = scenario
    payment = await record_payment(client, s)
    assert payment["pending_amount"] == 5000 and payment["status"] == "partially_paid"
    source = await s.db.rent_invoices.find_one({"_id": s.invoice})
    item = source[PENDING][0]

    await asyncio.gather(drain_intents(s.db), enqueue(s.db, "rent_invoices", source, item))
    assert await s.db.whatsapp_outbox.count_documents({"organization_id": s.org_id}) == 1
    row = await s.db.whatsapp_outbox.find_one({"organization_id": s.org_id})
    calls = []

    def handler(request):
        assert request.headers["Authorization"] == "Bearer fixture-secret"
        if request.method == "GET":
            assert request.url.path.endswith("/requests/req_fixture")
            assert request.url.params["external_tenant_id"] == s.external
            return httpx.Response(200, json={"success": True, "request": {
                "request_id": "req_fixture", "api_status": "completed", "delivery_status": "delivered",
            }})
        assert request.url.path == "/api/v1/integrations/events"
        calls.append((request.headers["Idempotency-Key"], json.loads(request.content)))
        return httpx.Response(429, headers={"Retry-After": "75"}) if len(calls) == 1 else accepted()

    now = utcnow()
    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(handler)) as http:
        bot = WhatsAppClient(http)
        assert not await process_delivery(s.db, config(False), bot, now)
        assert not calls
        await asyncio.gather(*(process_delivery(s.db, config(), bot, now) for _ in range(2)))
        assert len(calls) == 1
        await process_delivery(s.db, config(), bot, now + timedelta(seconds=74))
        assert len(calls) == 1
        await process_delivery(s.db, config(), bot, now + timedelta(seconds=75))
        await track_delivery(s.db, config(), bot, now + timedelta(minutes=3))

    assert len(calls) == 2 and calls[0] == calls[1]
    key, payload = calls[0]
    assert key == row["idempotency_key"]
    assert payload["external_tenant_id"] == s.external and payload["recipient"] == "+919100000002"
    assert payload["data"]["pending_amount"] == 5000
    assert payload["data"]["amount"] == 3000 and payload["data"]["payment_id"] == payment["id"]
    stored = await s.db.whatsapp_outbox.find_one({"_id": key})
    assert stored["attempts"] == 2 and stored["state"] == "accepted" and stored["delivery_status"] == "delivered"
    history = await client.get("/api/v1/whatsapp/deliveries", headers=headers(s.owner),
                               params={"property_id": str(s.property_a)})
    assert history.json()["data"][0]["request_id"] == "req_fixture"
    assert "context" not in history.json()["data"][0]


@pytest.mark.parametrize("blocked, reason", [
    ("organization", "organization_disabled"), ("property", "property_disabled"),
    ("consent", "recipient_ineligible"), ("missing_mapping", "integration_unverified"),
])
async def test_dispatch_rechecks_current_opt_in_and_mapping(client, scenario, blocked, reason):
    s = scenario
    await record_payment(client, s)
    await drain_intents(s.db)
    if blocked == "organization":
        await s.db.organizations.update_one({"_id": s.org}, {"$unset": {"settings.feature_whatsapp": ""}})
    elif blocked == "property":
        await client.put(f"/api/v1/properties/{s.property_a}", headers=headers(s.owner), json={"whatsapp_enabled": False})
    elif blocked == "consent":
        await s.db.tenants.update_one({"_id": s.resident}, {"$set": {"phone": "9100000003"}})
    else:
        await s.db.whatsapp_integrations.update_one({"_id": s.org_id}, {"$set": {"verified": False}})

    def unexpected(request):
        pytest.fail("A blocked notification attempted a platform request")

    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(unexpected)) as http:
        assert await process_delivery(s.db, config(), WhatsAppClient(http), utcnow())
    row = await s.db.whatsapp_outbox.find_one({"organization_id": s.org_id})
    assert (row["state"], row["reason"], row["attempts"]) == ("suppressed", reason, 0)


async def test_retry_rechecks_property_after_transient_failure(client, scenario):
    s = scenario
    await record_payment(client, s)
    await drain_intents(s.db)
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(503)

    now = utcnow()
    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(handler)) as http:
        bot = WhatsAppClient(http)
        await process_delivery(s.db, config(), bot, now)
        await s.db.properties.update_one({"_id": s.property_a}, {"$set": {"whatsapp_enabled": False}})
        await process_delivery(s.db, config(), bot, now + timedelta(minutes=1))
    row = await s.db.whatsapp_outbox.find_one({"organization_id": s.org_id})
    assert len(calls) == 1 and (row["state"], row["reason"]) == ("suppressed", "property_disabled")


async def test_claim_review_rejection_and_approved_partial_payment(client, scenario):
    s = scenario
    base = f"/api/v1/rent/invoices/{s.invoice}"
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        return accepted()

    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(handler)) as http:
        bot = WhatsAppClient(http)
        reported = await client.post(base + "/report-payment", headers=headers(s.account), json={"amount": 3000})
        assert reported.status_code == 200
        await drain_intents(s.db)
        await process_delivery(s.db, config(), bot, utcnow())
        rejection = await client.post(base + "/verify-payment", headers=headers(s.owner), json={
            "approved": False, "rejection_reason": "Reference did not match",
        })
        assert rejection.status_code == 200
        await drain_intents(s.db)
        await process_delivery(s.db, config(), bot, utcnow())
        assert (await client.post(base + "/report-payment", headers=headers(s.account), json={"amount": 2500})).status_code == 200
        approval = await client.post(base + "/verify-payment", headers=headers(s.owner), json={"approved": True})
        assert approval.json()["data"]["pending_amount"] == 5500
        await drain_intents(s.db)
        while await process_delivery(s.db, config(), bot, utcnow()):
            pass

    assert [request["event"] for request in requests] == ["platform.review", "platform.reject", "platform.payment"]
    assert requests[0]["recipient"] == "+919100000001"
    assert requests[2]["data"]["pending_amount"] == 5500


async def test_scheduled_reminders_are_idempotent_and_rechecked(scenario):
    s = scenario
    now = datetime(2026, 12, 10, 4, tzinfo=timezone.utc)
    await schedule_daily(s.db, now, config())
    await schedule_daily(s.db, now, config())
    await s.db.rent_invoices.update_one({"_id": s.invoice}, {"$set": {"status": "under_review"}})

    def unexpected(request):
        pytest.fail("A claim under review received a rent reminder")

    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(unexpected)) as http:
        while await process_delivery(s.db, config(), WhatsAppClient(http), now):
            pass
    rows = await s.db.whatsapp_outbox.find({"organization_id": s.org_id}).to_list(None)
    assert len(rows) == 1
    assert (rows[0]["event"], rows[0]["reason"], rows[0]["attempts"]) == (
        "rent.reminder.due_today", "reminder_deferred", 0,
    )


async def test_org_mapping_uniqueness_and_history_isolation(client, scenario):
    s = scenario
    other = ObjectId()
    await s.db.organizations.insert_one({"_id": other, "organization_code": str(other), "status": "active"})
    try:
        path = f"/api/v1/super-admin/organizations/{other}/whatsapp"
        result = await client.put(path, headers=headers(s.admin), json={
            "external_tenant_id": s.external, "credential_ref": "WHATSAPP_CREDENTIAL_SECOND",
        })
        assert result.status_code == 409
        forbidden = await client.put(path, headers=headers(s.owner), json={
            "external_tenant_id": "elsewhere", "credential_ref": "WHATSAPP_CREDENTIAL_THIRD",
        })
        assert forbidden.status_code == 403
        assert (await client.put(f"/api/v1/super-admin/organizations/{s.org}", headers=headers(s.admin),
                                 json={"settings": {"feature_whatsapp": False}})).status_code == 200
        org = await s.db.organizations.find_one({"_id": s.org})
        assert org["settings"] == {"feature_whatsapp": False, "rent_grace_period_days": 5}
        await s.db.whatsapp_outbox.insert_one({"organization_id": str(other), "request_id": "foreign", "created_at": utcnow()})
        result = await client.get("/api/v1/whatsapp/deliveries", headers=headers(s.owner))
        assert result.json()["data"] == []
    finally:
        await s.db.organizations.delete_one({"_id": other})
        await s.db.whatsapp_outbox.delete_many({"organization_id": str(other)})


async def test_announcement_enforces_each_recipients_building(client, scenario):
    s = scenario
    other = ObjectId()
    await s.db.tenants.insert_one({"_id": other, "organization_id": s.org_id, "phone": "9100000004"})
    await s.db.whatsapp_recipients.insert_one({
        "organization_id": s.org_id, "role": "tenant", "recipient_id": str(other),
        "phone": "+919100000004", "enabled": True,
    })
    await s.db.tenant_assignments.insert_many([
        {"organization_id": s.org_id, "tenant_id": str(s.resident), "is_active": True,
         "property_id": str(s.property_a), "unit_id": str(s.unit_a)},
        {"organization_id": s.org_id, "tenant_id": str(other), "is_active": True,
         "property_id": str(s.property_b), "unit_id": str(s.unit_b)},
    ])
    url = "/api/v1/announcements"
    response = await client.post(url, headers=headers(s.owner), json={
        "title": "Water interruption", "message": "Service resumes at noon.", "send_whatsapp": True,
    })
    assert response.status_code == 200
    await client.post(url, headers=headers(s.owner), json={"title": "In-app only", "message": "Welcome"})
    await drain_intents(s.db)
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return accepted()

    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(handler)) as http:
        while await process_delivery(s.db, config(), WhatsAppClient(http), utcnow()):
            pass

    assert len(bodies) == 1
    assert bodies[0]["recipient"] == "+919100000002"
    assert bodies[0]["data"]["property_id"] == str(s.property_a)
    rows = await s.db.whatsapp_outbox.find({"organization_id": s.org_id}).to_list(None)
    assert len(rows) == 2
    assert next(row for row in rows if row["property_id"] == str(s.property_b))["reason"] == "property_disabled"


async def test_cross_org_invoice_scope_is_rejected(client, scenario):
    s = scenario
    foreign_property = ObjectId()
    await s.db.properties.insert_one({
        "_id": foreign_property, "organization_id": str(ObjectId()), "name": "Foreign", "whatsapp_enabled": True,
    })
    try:
        await s.db.rent_invoices.update_one({"_id": s.invoice}, {"$set": {"property_id": str(foreign_property)}})
        await record_payment(client, s)
        await drain_intents(s.db)

        def unexpected(request):
            pytest.fail("A foreign property reached the platform")

        async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(unexpected)) as http:
            await process_delivery(s.db, config(), WhatsAppClient(http), utcnow())
        row = await s.db.whatsapp_outbox.find_one({"organization_id": s.org_id})
        assert row["reason"] == "property_disabled"
        response = await client.get("/api/v1/whatsapp/deliveries", headers=headers(s.owner),
                                    params={"property_id": str(foreign_property)})
        assert response.status_code == 404
    finally:
        await s.db.properties.delete_one({"_id": foreign_property})


async def test_platform_discovery_and_message_tracking_contract(scenario):
    s = scenario
    seen = []

    def handler(request):
        assert request.headers["Authorization"] == "Bearer fixture-secret"
        assert request.url.params["external_tenant_id"] == s.external
        seen.append(request.url.path)
        if request.url.path.endswith("/messages/wamid.fixture"):
            return httpx.Response(200, json={"success": True, "message": {
                "message_id": "wamid.fixture", "status": "delivered",
            }})
        return httpx.Response(200, json={"success": True})

    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(handler)) as http:
        bot = WhatsAppClient(http)
        mapping = {"external_tenant_id": s.external}
        await bot.templates(mapping, "fixture-secret")
        await bot.events(mapping, "fixture-secret")
        await bot.usage(mapping, "fixture-secret")
        await bot.health(mapping, "fixture-secret")
        message = await bot.message_status(mapping, "fixture-secret", "wamid.fixture")
    assert message.delivery_status == "delivered"
    assert [path.removeprefix("/api/v1/integrations/") for path in seen] == [
        "templates", "events", "usage", "status", "messages/wamid.fixture",
    ]


async def test_combined_onboarding_uses_one_portal_event_without_credentials(client, scenario):
    s = scenario
    await s.db.units.update_one({"_id": s.unit_a}, {"$set": {
        "status": "vacant", "monthly_rent": 8000, "maintenance_charge": 0, "security_deposit": 0,
    }})
    response = await client.post("/api/v1/tenants", headers=headers(s.owner), json={
        "full_name": "New Resident", "phone": "9100000007", "email": f"new-{s.external.lower()}@example.com",
        "create_portal_access": True, "portal_password": "temporary-test-password",
        "assignment": {"property_id": str(s.property_a), "unit_id": str(s.unit_a), "joining_date": "2026-12-10"},
    })
    assert response.status_code == 201, response.text
    resident = response.json()["data"]["id"]
    consent = await client.put(
        f"/api/v1/super-admin/organizations/{s.org}/whatsapp/recipients/tenant/{resident}",
        headers=headers(s.admin), json={"enabled": True, "phone": "+919100000007"},
    )
    assert consent.status_code == 200
    mapping = await s.db.whatsapp_integrations.find_one({"_id": s.org_id})
    await s.db.whatsapp_integrations.update_one(
        {"_id": s.org_id}, {"$set": {"events": {**mapping["events"], "portal.access_ready": "platform.portal"}}},
    )
    await drain_intents(s.db)
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return accepted()

    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(handler)) as http:
        await process_delivery(s.db, config(), WhatsAppClient(http), utcnow())
    assert len(bodies) == 1 and bodies[0]["event"] == "platform.portal"
    assert bodies[0]["data"]["joining_date"] == "2026-12-10"
    assert bodies[0]["data"]["unit_id"] == str(s.unit_a)
    assert "password" not in json.dumps(bodies[0])
    assert await s.db.whatsapp_outbox.count_documents({"organization_id": s.org_id}) == 1


async def test_mapping_verification_checks_discovery_and_resets_on_edit(client, scenario, monkeypatch):
    s = scenario
    from app.api.routes import whatsapp
    path = f"/api/v1/super-admin/organizations/{s.org}/whatsapp"
    schema = {"required": ["proof_url"]}

    async def health(client, mapping, secret):
        assert secret == "fixture-secret"
        return {"available": True, "whatsapp_enabled": True, "whatsapp_configured": True, "external_tenant_id": s.external}

    async def events(client, mapping, secret):
        return {"events": [{"event_name": "rent.payment.confirmed", "pinned_version": 1, "input_schema": schema}]}

    monkeypatch.setattr(whatsapp.WhatsAppClient, "health", health)
    monkeypatch.setattr(whatsapp.WhatsAppClient, "events", events)
    invalid = await client.post(path + "/sync", headers=headers(s.admin))
    assert invalid.status_code == 200
    invalid_body = invalid.json()
    assert invalid_body["verified"] is False
    assert invalid_body["readiness"]["integration_status"] == "incompatible_contract"
    assert "proof_url" in json.dumps(invalid_body)

    schema["required"] = ["payment_id", "pending_amount"]
    verified = await client.post(path + "/sync", headers=headers(s.admin))
    assert verified.status_code == 200
    verified_body = verified.json()
    assert verified_body["verified"] is True
    assert verified_body["readiness"]["integration_status"] == "ready"
    assert verified_body["readiness"]["live_delivery_ready"] is False
    assert settings.WHATSAPP_DELIVERY_ENABLED is False


async def test_due_reminder_coalesces_with_recent_invoice_issuance(scenario):
    s = scenario
    now = datetime(2026, 12, 10, 4, tzinfo=timezone.utc)
    await s.db.whatsapp_outbox.insert_one({
        "organization_id": s.org_id, "source": "rent_invoices", "source_id": str(s.invoice),
        "event": "rent.invoice.updated", "stage": "issued", "state": "accepted",
        "accepted_at": now - timedelta(hours=1),
    })
    await schedule_daily(s.db, now, config())

    def unexpected(request):
        pytest.fail("A recently communicated invoice produced a duplicate reminder")

    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(unexpected)) as http:
        assert await process_delivery(s.db, config(), WhatsAppClient(http), now)
    reminder = await s.db.whatsapp_outbox.find_one({
        "organization_id": s.org_id, "event": "rent.reminder.due_today",
    })
    assert reminder["reason"] == "stale_event"


@pytest.mark.parametrize(("day", "stage"), [(7, "upcoming"), (10, "due_today"), (12, "overdue"), (15, "follow_up")])
async def test_default_schedule_initiates_at_nine_ist_once(scenario, day, stage):
    s = scenario
    before = datetime(2026, 12, day, 3, 29, 59, tzinfo=timezone.utc)
    at = before + timedelta(seconds=1)
    await schedule_daily(s.db, before, config(False))
    assert await s.db.whatsapp_outbox.count_documents({"organization_id": s.org_id}) == 0
    await asyncio.gather(*(schedule_daily(s.db, at, config(False)) for _ in range(3)))
    await schedule_daily(s.db, at + timedelta(hours=4), config(False))
    rows = await s.db.whatsapp_outbox.find({"organization_id": s.org_id}).to_list(None)
    assert len(rows) == 1
    assert (rows[0]["event"], rows[0]["state"], rows[0]["attempts"]) == (f"rent.reminder.{stage}", "queued", 0)
    assert rows[0]["when"].replace(tzinfo=timezone.utc) == at


async def test_background_worker_initiates_without_any_http_requests(scenario, monkeypatch):
    s = scenario
    from app.services import whatsapp_delivery

    now = datetime(2026, 12, 15, 3, 30, tzinfo=timezone.utc)
    monkeypatch.setattr(whatsapp_delivery, "utcnow", lambda: now)
    worker = asyncio.create_task(whatsapp_delivery.run_whatsapp(s.db, config(False)))
    try:
        async def queued():
            while True:
                row = await s.db.whatsapp_outbox.find_one({"organization_id": s.org_id})
                if row:
                    return row
                await asyncio.sleep(0.01)

        row = await asyncio.wait_for(queued(), timeout=3)
        assert row["event"] == "rent.reminder.follow_up"
        assert row["attempts"] == 0
    finally:
        worker.cancel()
        with pytest.raises(asyncio.CancelledError):
            await worker


async def test_org_overrides_inherit_in_buildings_respect_type_and_reuse_key(client, scenario):
    s = scenario
    path = f"/api/v1/super-admin/organizations/{s.org}"
    rules = {
        "delivery_time": "11:00",
        "upcoming": {"enabled": False, "days": 3},
        "overdue": {"enabled": True, "days": 4, "delivery_time": "12:15"},
        "follow_up": {"enabled": False, "days": 5},
        "payment_confirmation": False,
    }
    response = await client.put(path, headers=headers(s.admin), json={"settings": {"whatsapp_rent_notifications": rules}})
    assert response.status_code == 200
    invalid = await client.put(path, headers=headers(s.admin), json={
        "settings": {"whatsapp_rent_notifications": {**rules, "delivery_time": "25:00"}},
    })
    assert invalid.status_code == 422
    saved = await s.db.organizations.find_one({"_id": s.org})
    assert saved["settings"]["rent_grace_period_days"] == 5
    assert (await client.put(path, headers=headers(s.owner), json={"settings": {"whatsapp_rent_notifications": rules}})).status_code == 403
    original = await s.db.rent_invoices.find_one({"_id": s.invoice})
    second = ObjectId()
    await s.db.rent_invoices.insert_one({
        **original, "_id": second, "property_id": str(s.property_b), "unit_id": str(s.unit_b), "invoice_number": "INV-B",
    })
    for day in (7, 12, 15):
        await schedule_daily(s.db, datetime(2026, 12, day, 9, tzinfo=timezone.utc), config())
    await schedule_daily(s.db, datetime(2026, 12, 14, 6, 44, tzinfo=timezone.utc), config())
    assert await s.db.whatsapp_outbox.count_documents({"organization_id": s.org_id}) == 0
    at = datetime(2026, 12, 14, 6, 45, tzinfo=timezone.utc)
    await schedule_daily(s.db, at, config())
    initial = await s.db.whatsapp_outbox.find({"organization_id": s.org_id}).to_list(None)
    assert len(initial) == 2 and {row["property_id"] for row in initial} == {str(s.property_a), str(s.property_b)}
    assert all(row["event"] == "rent.reminder.overdue" for row in initial)

    rules["overdue"]["delivery_time"] = "13:15"
    assert (await client.put(path, headers=headers(s.admin), json={"settings": {"whatsapp_rent_notifications": rules}})).status_code == 200
    mapping = await s.db.whatsapp_integrations.find_one({"_id": s.org_id})
    await s.db.whatsapp_integrations.update_one({"_id": s.org_id}, {"$set": {
        "events": {**mapping["events"], "rent.reminder.overdue": "platform.overdue"},
        "verified_at": at - timedelta(days=1),
    }})
    requests = []
    def handler(request):
        requests.append(json.loads(request.content))
        return accepted()

    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(handler)) as http:
        bot = WhatsAppClient(http)
        while await process_delivery(s.db, config(), bot, at):
            pass
        assert not requests
        at += timedelta(hours=1)
        await schedule_daily(s.db, at, config())
        while await process_delivery(s.db, config(), bot, at):
            pass
        assert len(requests) == 1 and requests[0]["data"]["property_id"] == str(s.property_a)
    final = await s.db.whatsapp_outbox.find({"organization_id": s.org_id}).to_list(None)
    assert {row["_id"] for row in final} == {row["_id"] for row in initial}


async def test_due_reminder_resumes_with_current_partial_balance_and_stops_after_payment(scenario):
    s = scenario
    now = datetime(2026, 12, 10, 4, tzinfo=timezone.utc)
    await s.db.whatsapp_integrations.update_one({"_id": s.org_id}, {"$set": {"verified_at": now - timedelta(days=5)}})
    await schedule_daily(s.db, now, config())
    await s.db.rent_invoices.update_one({"_id": s.invoice}, {"$set": {"status": "under_review", "payment_claimed": True}})
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        return accepted()

    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(handler)) as http:
        bot = WhatsAppClient(http)
        assert await process_delivery(s.db, config(), bot, now)
        assert not requests
        await s.db.rent_invoices.update_one({"_id": s.invoice}, {"$set": {
            "status": "partially_paid", "payment_claimed": False, "paid_amount": 2000, "pending_amount": 6000,
        }})
        assert await process_delivery(s.db, config(), bot, now + timedelta(minutes=5))
        assert len(requests) == 1 and requests[0]["data"]["pending_amount"] == 6000
        await schedule_daily(s.db, now + timedelta(days=2), config())
        await s.db.rent_invoices.update_one({"_id": s.invoice}, {"$set": {"status": "paid", "pending_amount": 0}})
        await process_delivery(s.db, config(), bot, now + timedelta(days=2))
        await schedule_daily(s.db, now + timedelta(days=5), config())
        assert not await process_delivery(s.db, config(), bot, now + timedelta(days=5))
        assert len(requests) == 1


async def test_payment_confirmation_toggle_blocks_even_after_payment_is_saved(client, scenario):
    s = scenario
    await record_payment(client, s)
    await drain_intents(s.db)
    await s.db.organizations.update_one({"_id": s.org}, {"$set": {
        "settings.whatsapp_rent_notifications.payment_confirmation": False,
    }})

    def unexpected(request):
        pytest.fail("Payment confirmation was disabled")

    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(unexpected)) as http:
        assert await process_delivery(s.db, config(), WhatsAppClient(http), utcnow())
    outbox = await s.db.whatsapp_outbox.find_one({"organization_id": s.org_id})
    assert outbox["reason"] == "notification_type_disabled"
    assert await s.db.payments.count_documents({"organization_id": s.org_id}) == 1


async def test_recorded_payment_api_retries_keep_one_receipt_and_notification(client, scenario):
    s = scenario
    url = "/api/v1/rent/payments"
    data = {"invoice_id": str(s.invoice), "amount": 2000, "payment_method": "cash"}
    auth = {**headers(s.owner), "Idempotency-Key": "same-partial-payment"}
    first, repeat = await asyncio.gather(*(client.post(url, headers=auth, json=data) for _ in range(2)))
    assert first.status_code == repeat.status_code == 201
    assert first.json() == repeat.json()
    conflict = await client.post(url, headers=auth, json={**data, "amount": 2100})
    assert conflict.status_code == 409
    await drain_intents(s.db)
    assert await s.db.payments.count_documents({"organization_id": s.org_id}) == 1
    assert await s.db.whatsapp_outbox.count_documents({"organization_id": s.org_id}) == 1
    invoice = await s.db.rent_invoices.find_one({"_id": s.invoice})
    assert invoice["pending_amount"] == 6000


async def test_verified_payment_api_retries_keep_one_receipt_and_notification(client, scenario):
    s = scenario
    url = f"/api/v1/rent/invoices/{s.invoice}"
    report = await client.post(url + "/report-payment", headers=headers(s.account), json={"amount": 2500})
    assert report.status_code == 200
    claim = report.json()["data"]["reported_at"]
    request = {"approved": True, "reported_at": claim}
    original, repeated = await asyncio.gather(*(
        client.post(url + "/verify-payment", headers=headers(s.owner), json=request) for _ in range(2)
    ))
    assert original.status_code == repeated.status_code == 200
    assert original.json() == repeated.json()
    await drain_intents(s.db)
    assert await s.db.payments.count_documents({"organization_id": s.org_id}) == 1
    assert await s.db.whatsapp_outbox.count_documents({"organization_id": s.org_id, "event": "rent.payment.confirmed"}) == 1


async def test_worker_recovers_payment_after_interrupted_owner_request(scenario, monkeypatch):
    s = scenario
    from app.schemas.rent import PaymentCreate
    from app.services import rent_payment_operations

    invoice = await s.db.rent_invoices.find_one({"_id": s.invoice})
    data = PaymentCreate(invoice_id=str(s.invoice), amount=1500, payment_method="cash")
    with monkeypatch.context() as monkey:
        async def interrupted(*args):
            raise RuntimeError("interrupted before receipt write")

        monkey.setattr(rent_payment_operations, "finish_rent_payment", interrupted)
        with pytest.raises(RuntimeError, match="interrupted"):
            await rent_payment_operations.apply_rent_payment(s.db, invoice, str(s.owner), data, key="recovery-key")

    await asyncio.gather(*(rent_payment_operations.recover_rent_payments(s.db) for _ in range(2)))
    await drain_intents(s.db)
    saved = await rent_payment_operations.apply_rent_payment(s.db, invoice, str(s.owner), data, key="recovery-key")
    assert saved["pending_amount"] == 6500
    assert await s.db.payments.count_documents({"organization_id": s.org_id}) == 1
    assert await s.db.whatsapp_outbox.count_documents({"organization_id": s.org_id, "event": "rent.payment.confirmed"}) == 1


async def test_live_type_switch_disables_a_queued_reminder(client, scenario):
    s = scenario
    now = datetime(2026, 12, 10, 4, tzinfo=timezone.utc)
    await schedule_daily(s.db, now, config())
    updated = await client.put(f"/api/v1/super-admin/organizations/{s.org}", headers=headers(s.admin), json={
        "settings": {"whatsapp_rent_notifications": {"due_today": {"enabled": False}}},
    })
    assert updated.status_code == 200

    def unexpected(request):
        pytest.fail("A disabled reminder reached the platform")

    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(unexpected)) as http:
        assert await process_delivery(s.db, config(), WhatsAppClient(http), now)
    reminders = await s.db.whatsapp_outbox.find({"organization_id": s.org_id}).to_list(None)
    assert len(reminders) == 1 and reminders[0]["reason"] == "notification_type_disabled"


async def test_concurrent_distinct_partial_payments_remain_separate(client, scenario):
    s = scenario
    request = {"invoice_id": str(s.invoice), "amount": 2000, "payment_method": "cash"}
    results = await asyncio.gather(*(
        client.post("/api/v1/rent/payments", headers={**headers(s.owner), "Idempotency-Key": key}, json=request)
        for key in ("first-instalment", "second-instalment")
    ))
    assert all(result.status_code == 201 for result in results)
    assert {result.json()["data"]["pending_amount"] for result in results} == {4000, 6000}
    await drain_intents(s.db)
    assert await s.db.payments.count_documents({"organization_id": s.org_id}) == 2
    assert await s.db.whatsapp_outbox.count_documents({"organization_id": s.org_id, "event": "rent.payment.confirmed"}) == 2
