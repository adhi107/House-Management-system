"""Completion regressions: isolated DB fixtures and mocked central transport only."""
import asyncio
from datetime import timedelta
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4
import json

from bson import ObjectId
import httpx
from pydantic import SecretStr
import pytest

from app.config.settings import settings
from app.services.whatsapp_client import WhatsAppClient, PlatformError, Submission, PLATFORM_BASE_URL
from app.services.whatsapp_contracts import local_schema, validate_data, checked_schema
from app.services.whatsapp_delivery import process_delivery, submit, track_delivery
from app.services.whatsapp_events import EVENT_FIELDS, intent, enqueue, drain_intents, incompatible_mapping
from app.utils.helpers import utcnow
from tests.test_multitenancy import client
from tests.test_whatsapp import scenario, setup_db, headers, config, record_payment


async def accepted_payment(client, s):
    payment = await record_payment(client, s, 2000)
    await drain_intents(s.db)
    seen = []
    def respond(request):
        seen.append(json.loads(request.content))
        return httpx.Response(202, json={"success": True, "request_id": "lookup-original", "correlation_id": "corr-original", "status": "queued"})
    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(respond)) as http:
        await process_delivery(s.db, config(), WhatsAppClient(http), utcnow())
    assert len(seen) == 1
    return payment


async def lookup_access(client, s):
    response = await client.post(f"/api/v1/super-admin/organizations/{s.org}/whatsapp/lookup-key", headers=headers(s.admin), json={"days": 1})
    assert response.status_code == 200, response.text
    token = response.json()["key"]
    mapping = await s.db.whatsapp_integrations.find_one({"_id": s.org_id})
    assert token not in str(mapping)
    assert mapping["lookup_key_hash"] == sha256(token.encode()).hexdigest()
    return {"Authorization": f"Bearer {token}", "X-WhatsApp-Recipient": "+919100000002"}


def params(s):
    return {"request_id": "lookup-original", "external_tenant_id": s.external}


async def test_lookup_current_values_receipt_and_only_verified_configured_options(client, scenario):
    s = scenario
    payment = await accepted_payment(client, s)
    auth = await lookup_access(client, s)
    url = f"/api/v1/whatsapp/business/invoices/{s.invoice}"
    first = await client.get(url, headers=auth, params=params(s))
    assert first.status_code == 200, first.text
    data = first.json()["data"]
    assert data["balance"]["resident_outstanding_amount"] == 6000
    assert data["administrator_contact"] == {"available": False}
    assert data["payment_options"] == {"available": False, "options": []}
    assert first.headers["cache-control"] == "no-store"
    await s.db.rent_invoices.update_one({"_id": s.invoice}, {"$set": {"pending_amount": 1500, "paid_amount": 6500}})
    await s.db.organizations.update_one({"_id": s.org}, {"$set": {"contact_details.phone": "+919100000009"}})
    admin_url = f"/api/v1/super-admin/organizations/{s.org}/whatsapp/business-settings"
    rejected = await client.put(admin_url, headers=headers(s.admin), json={"payment_options": [{"method": "cash", "instructions": "Pay at the property office"}]})
    assert rejected.status_code == 422
    accepted = await client.put(admin_url, headers=headers(s.admin), json={
        "public_contact_source": "organization", "payment_options": [{"method": "cash", "instructions": "Pay at the property office"}],
        "payment_options_verified": True, "verification_reference": "authorized-office-policy",
    })
    assert accepted.status_code == 200
    current = (await client.get(url, headers=auth, params=params(s))).json()["data"]
    assert current["invoice"]["pending_amount"] == 1500
    assert current["administrator_contact"]["phone"] == "+919100000009"
    assert current["payment_options"]["available"] is True
    assert "payment_link" not in str(current) and "receipt_url" not in str(current)
    receipt = await client.get(f"/api/v1/whatsapp/business/payments/{payment['id']}", headers=auth, params=params(s))
    assert receipt.status_code == 200
    assert receipt.json()["data"]["amount"] == 2000
    assert receipt.json()["data"]["receipt_number"] == payment["receipt_number"]
    assert "transaction_reference" not in receipt.json()["data"]
    assert "pending_rent_payments" not in first.text and "recipient_hash" not in first.text


@pytest.mark.parametrize("blocked", ["tenant", "recipient", "request", "invoice", "consent", "phone_changed", "property", "organization", "expiry", "revoke"])
async def test_lookup_isolation_and_revocation(client, scenario, blocked):
    s = scenario
    await accepted_payment(client, s)
    auth = await lookup_access(client, s)
    query = params(s)
    invoice_id = str(s.invoice)
    if blocked == "tenant": query["external_tenant_id"] = "foreign"
    elif blocked == "recipient": auth["X-WhatsApp-Recipient"] = "+919100000001"
    elif blocked == "request": query["request_id"] = "foreign-request"
    elif blocked == "invoice":
        other = ObjectId()
        original = await s.db.rent_invoices.find_one({"_id": s.invoice})
        await s.db.rent_invoices.insert_one({**original, "_id": other, "unit_id": str(ObjectId()), "tenant_id": str(ObjectId()), "invoice_number": "OTHER"})
        invoice_id = str(other)
    elif blocked == "consent": await s.db.whatsapp_recipients.update_one({"organization_id": s.org_id, "role": "tenant"}, {"$set": {"enabled": False}})
    elif blocked == "phone_changed": await s.db.tenants.update_one({"_id": s.resident}, {"$set": {"phone": "+919100000099"}})
    elif blocked == "property": await s.db.properties.update_one({"_id": s.property_a}, {"$set": {"whatsapp_enabled": False}})
    elif blocked == "organization": await s.db.organizations.update_one({"_id": s.org}, {"$set": {"status": "suspended"}})
    elif blocked == "expiry": await s.db.whatsapp_integrations.update_one({"_id": s.org_id}, {"$set": {"lookup_key_expires_at": utcnow() - timedelta(seconds=1)}})
    elif blocked == "revoke":
        assert (await client.delete(f"/api/v1/super-admin/organizations/{s.org}/whatsapp/lookup-key", headers=headers(s.admin))).status_code == 200
    response = await client.get(f"/api/v1/whatsapp/business/invoices/{invoice_id}", headers=auth, params=query)
    assert response.status_code in (401, 403, 404), response.text
    assert "data" not in response.json()


async def test_outbound_and_browser_credentials_cannot_read_business_api_and_role_cannot_rotate(client, scenario):
    s = scenario
    await accepted_payment(client, s)
    url = f"/api/v1/whatsapp/business/invoices/{s.invoice}"
    for auth in ({}, headers(s.owner), {"Authorization": "Bearer fixture-secret"}):
        response = await client.get(url, headers={**auth, "X-WhatsApp-Recipient": "+919100000002"}, params=params(s))
        assert response.status_code == 401
    denied = await client.post(f"/api/v1/super-admin/organizations/{s.org}/whatsapp/lookup-key", headers=headers(s.owner), json={})
    assert denied.status_code == 403
    auth = await lookup_access(client, s)
    old = auth.copy()
    auth = await lookup_access(client, s)
    assert (await client.get(url, headers=old, params=params(s))).status_code == 401
    assert (await client.get(url, headers=auth, params=params(s))).status_code == 200
    assert (await client.get(f"/api/v1/whatsapp/business/payments/{ObjectId()}", headers=auth, params=params(s))).status_code == 404


async def test_owner_review_lookup_uses_original_owner_not_resident_and_claim_remains_read_only(client, scenario):
    s = scenario
    await client.post(f"/api/v1/rent/invoices/{s.invoice}/report-payment", headers=headers(s.account), json={"amount": 2500})
    await drain_intents(s.db)
    def respond(request): return httpx.Response(202, json={"success": True, "request_id": "lookup-original"})
    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(respond)) as http:
        await process_delivery(s.db, config(), WhatsAppClient(http), utcnow())
    auth = await lookup_access(client, s)
    auth["X-WhatsApp-Recipient"] = "+919100000001"
    response = await client.get(f"/api/v1/whatsapp/business/invoices/{s.invoice}", headers=auth, params=params(s))
    assert response.status_code == 200, response.text
    assert response.json()["data"]["claim"]["status"] == "pending_verification"
    assert response.json()["data"]["balance"]["resident_under_review_amount"] == 8000
    assert await s.db.payments.count_documents({"organization_id": s.org_id}) == 0


async def test_long_retry_after_and_exact_encrypted_replay_after_lost_acceptance(client, scenario):
    s = scenario
    await record_payment(client, s)
    await drain_intents(s.db)
    seen = []
    def respond(request):
        seen.append((request.headers["Idempotency-Key"], request.content))
        if len(seen) == 1: raise httpx.ReadTimeout("lost after acceptance", request=request)
        return httpx.Response(202, json={"success": True, "request_id": "same-central-request"})
    now = utcnow()
    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(respond)) as http:
        bot = WhatsAppClient(http)
        await process_delivery(s.db, config(), bot, now)
        row = await s.db.whatsapp_outbox.find_one({"organization_id": s.org_id})
        assert row["outcome_uncertain"] and row["payload_ciphertext"]
        assert "9100000002" not in row["payload_ciphertext"]
        await process_delivery(s.db, config(), bot, now + timedelta(minutes=1))
    assert seen[0] == seen[1]
    async def throttled(*args): raise PlatformError(retryable=True, retry_after=7200, status_code=429)
    result = await submit(SimpleNamespace(submit=throttled), "fixture", {"attempts": 0, "idempotency_key": "key"}, {}, now)
    assert result["available_at"] == now + timedelta(seconds=7200)


async def test_changed_retry_payload_is_explicitly_uncertain_and_never_resent(client, scenario):
    s = scenario
    await record_payment(client, s)
    await drain_intents(s.db)
    calls = []
    def respond(request):
        calls.append(request)
        raise httpx.ReadTimeout("unknown", request=request)
    now = utcnow()
    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(respond)) as http:
        await process_delivery(s.db, config(), WhatsAppClient(http), now)
        await s.db.organizations.update_one({"_id": s.org}, {"$set": {"name": "Renamed"}})
        await process_delivery(s.db, config(), WhatsAppClient(http), now + timedelta(minutes=1))
    row = await s.db.whatsapp_outbox.find_one({"organization_id": s.org_id})
    assert len(calls) == 1
    assert row["state"] == "reconciliation_required" and row["outcome_uncertain"] is True


async def test_tracking_after_mapping_unverified_and_expiry_with_lifecycle(client, scenario):
    s = scenario
    await accepted_payment(client, s)
    now = utcnow()
    await s.db.whatsapp_integrations.update_one({"_id": s.org_id}, {"$set": {"verified": False}})
    await s.db.whatsapp_outbox.update_one({"organization_id": s.org_id}, {"$set": {"tracking_at": now}})
    report = {
        "request_id": "lookup-original", "api_status": "completed", "execution_status": "completed",
        "callback_status": "pending", "delivery_status": "sent", "message_id": "wamid.demo", "correlation_id": "corr-test",
        "error": {"code": "WAITING", "message": "must not be persisted"},
    }
    def respond(request):
        assert request.method == "GET"
        return httpx.Response(200, json={"success": True, "request": report})
    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(respond)) as http:
        await track_delivery(s.db, config(), WhatsAppClient(http), now)
        row = await s.db.whatsapp_outbox.find_one({"organization_id": s.org_id})
        assert row["execution_status"] == "completed" and row["callback_status"] == "pending"
        assert row["message_id"] == "wamid.demo" and row["correlation_id"] == "corr-test"
        assert row["error_code"] == "WAITING" and "must not be persisted" not in str(row)
        report["delivery_status"] = "delivered"
        report.pop("error")
        await track_delivery(s.db, config(), WhatsAppClient(http), now + timedelta(minutes=6))
        completed = await s.db.whatsapp_outbox.find_one({"_id": row["_id"]})
        assert completed["delivery_status"] == "delivered" and completed["error_code"] is None
        expired_id = uuid4().hex
        await s.db.whatsapp_outbox.insert_one({**row, "_id": expired_id, "accepted_at": now - timedelta(days=8)})
        await track_delivery(s.db, config(), WhatsAppClient(http), now)
    row = await s.db.whatsapp_outbox.find_one({"_id": expired_id})
    assert row["tracking_status"] == "expired_unknown" and row["delivery_status"] == "sent"


async def test_verified_contract_snapshot_is_enforced_before_post(client, scenario, monkeypatch):
    s = scenario
    from app.api.routes import whatsapp
    schema = local_schema("rent.payment.confirmed")
    schema["properties"]["amount"]["maximum"] = 1000
    async def health(*args): return {"available": True, "whatsapp_enabled": True, "whatsapp_configured": True, "external_tenant_id": s.external}
    async def events(*args): return {"events": [{"event_name": "platform.payment", "source_event": "rent.payment.confirmed", "pinned_version": 1, "input_schema": schema}]}
    monkeypatch.setattr(whatsapp.WhatsAppClient, "health", health)
    monkeypatch.setattr(whatsapp.WhatsAppClient, "events", events)
    response = await client.post(f"/api/v1/super-admin/organizations/{s.org}/whatsapp/sync", headers=headers(s.admin))
    assert response.status_code == 200 and response.json()["verified"] is True
    await record_payment(client, s, 2000)
    await drain_intents(s.db)
    async def unexpected(*args): pytest.fail("Out-of-contract data must not be posted")
    await process_delivery(s.db, config(), SimpleNamespace(submit=unexpected, envelope=WhatsAppClient.envelope), utcnow())
    row = await s.db.whatsapp_outbox.find_one({"organization_id": s.org_id})
    assert row["reason"] == "event_schema_invalid" and row["invalid_fields"] == ["amount"]


def test_contract_validation_is_full_and_never_fetches_remote_references():
    assert incompatible_mapping("rent.payment.confirmed", {}) == {"$schema"}
    with pytest.raises(ValueError): checked_schema({"$ref": "https://untrusted.invalid/schema"})
    assert incompatible_mapping("rent.payment.confirmed", {"properties": {"amount": {"type": "string"}}}) == {"amount"}


async def test_assigned_external_id_can_differ_from_client_code(client, scenario, monkeypatch):
    s = scenario
    from app.services import whatsapp_credentials
    import base64
    monkeypatch.setattr(settings, "WHATSAPP_MASTER_KEY", SecretStr(base64.urlsafe_b64encode(bytes(range(32))).decode()))
    async def valid(external, key): assert external == "ASSIGNED-EXTERNAL" and key == "new-sandbox-key"
    monkeypatch.setattr(whatsapp_credentials, "validate_credential", valid)
    response = await client.put(f"/api/v1/super-admin/organizations/{s.org}", headers=headers(s.admin), json={
        "whatsapp_external_tenant_id": "ASSIGNED-EXTERNAL", "whatsapp_api_key": "new-sandbox-key",
    })
    assert response.status_code == 200, response.text
    mapping = await s.db.whatsapp_integrations.find_one({"_id": s.org_id})
    assert mapping["external_tenant_id"] == "ASSIGNED-EXTERNAL"
    assert whatsapp_credentials.resolve_credential(mapping) == "new-sandbox-key"
    assert mapping["verified"] is False


async def test_recipient_directory_and_consent_audit_are_admin_only(client, scenario):
    s = scenario
    path = f"/api/v1/super-admin/organizations/{s.org}/whatsapp/recipients"
    denied = await client.get(path, headers=headers(s.owner))
    assert denied.status_code == 403
    response = await client.get(path, headers=headers(s.admin))
    assert response.status_code == 200 and response.json()["data"][0]["enabled"] is True
    result = await client.put(path + f"/tenant/{s.resident}", headers=headers(s.admin), json={
        "enabled": False, "consent_source": "resident request", "consent_reference": "case-1",
    })
    assert result.status_code == 200
    consent = await s.db.whatsapp_recipients.find_one({"organization_id": s.org_id, "role": "tenant"})
    assert consent["history"][-1]["enabled"] is False
    assert consent["history"][-1]["reference"] == "case-1"
    history = await client.get(f"/api/v1/super-admin/organizations/{s.org}/whatsapp/deliveries", headers=headers(s.admin))
    assert history.status_code == 200


@pytest.mark.parametrize("event", list(EVENT_FIELDS))
async def test_all_sixteen_real_business_producers_generate_valid_dynamic_payloads(client, scenario, event):
    s = scenario
    now = utcnow()
    await s.db.whatsapp_integrations.update_one({"_id": s.org_id}, {"$set": {
        "events": {name: f"test.{name}" for name in EVENT_FIELDS},
        "contracts": {name: local_schema(name) for name in EVENT_FIELDS},
    }})
    await s.db.units.update_one({"_id": s.unit_a}, {"$set": {
        "status": "vacant", "monthly_rent": 8000, "maintenance_charge": 0, "security_deposit": 0,
    }})
    await s.db.properties.update_one({"_id": s.property_a}, {"$set": {"owner_id": str(s.owner), "address": "Test address", "city": "Test City", "pincode": "500001"}})
    if event.startswith("rent.reminder."):
        from app.services.whatsapp_events import schedule_daily
        from app.services.unit_occupancy import INDIA_TIME
        offset = {"upcoming": -3, "due_today": 0, "overdue": 2, "follow_up": 5}[event.rsplit(".", 1)[1]]
        due = (now.astimezone(INDIA_TIME).date() - timedelta(days=offset)).isoformat()
        await s.db.organizations.update_one({"_id": s.org}, {"$set": {"settings.whatsapp_rent_notifications.delivery_time": "00:00"}})
        await s.db.rent_invoices.update_one({"_id": s.invoice}, {"$set": {"due_date": due}})
        await schedule_daily(s.db, now, config())
    elif event == "rent.invoice.updated":
        response = await client.post("/api/v1/rent/invoices", headers=headers(s.owner), json={
            "tenant_id": str(s.resident), "unit_id": str(s.unit_a), "property_id": str(s.property_a),
            "billing_month": "2027-01", "rent_amount": 8000, "due_date": "2027-01-05",
        })
        assert response.status_code == 201, response.text
    elif event == "rent.payment.confirmed":
        await record_payment(client, s)
    elif event in ("rent.payment.review_required", "rent.payment.not_verified"):
        base = f"/api/v1/rent/invoices/{s.invoice}"
        assert (await client.post(base + "/report-payment", headers=headers(s.account), json={"amount": 2500})).status_code == 200
        if event.endswith("not_verified"):
            assert (await client.post(base + "/verify-payment", headers=headers(s.owner), json={"approved": False, "rejection_reason": "Check the reference"})).status_code == 200
    elif event.startswith("booking."):
        rooms = await client.get("/api/v1/room-bookings/rooms")
        assert rooms.status_code == 200
        room = next(row for row in rooms.json()["data"] if row["id"] == str(s.unit_a))
        response = await client.post("/api/v1/room-bookings/requests", json={
            "request_key": str(uuid4()), "unit_id": str(s.unit_a), "quote": room["quote"],
            "move_in_date": now.date().isoformat(), "full_name": "Test Applicant", "phone": "9100000007",
        })
        assert response.status_code == 201, response.text
        if event == "booking.status_changed":
            booking = response.json()["id"]
            confirmed = await client.put(f"/api/v1/room-bookings/requests/{booking}", headers=headers(s.owner), json={"action": "confirm"})
            assert confirmed.status_code == 200, confirmed.text
            consent = await client.put(f"/api/v1/super-admin/organizations/{s.org}/whatsapp/recipients/applicant/{booking}", headers=headers(s.admin), json={"enabled": True, "phone": "+919100000007"})
            assert consent.status_code == 200
    elif event == "portal.access_ready":
        response = await client.post("/api/v1/tenants", headers=headers(s.owner), json={
            "full_name": "Portal Test Resident", "phone": "9100000007", "email": f"portal-{s.external}@example.com",
            "create_portal_access": True, "portal_password": "temporary-test-password",
        })
        assert response.status_code == 201, response.text
        resident = response.json()["data"]["id"]
        assert (await client.put(f"/api/v1/super-admin/organizations/{s.org}/whatsapp/recipients/tenant/{resident}", headers=headers(s.admin), json={"enabled": True, "phone": "+919100000007"})).status_code == 200
    elif event == "occupancy.updated":
        response = await client.post("/api/v1/tenants/assign", headers=headers(s.owner), json={
            "tenant_id": str(s.resident), "unit_id": str(s.unit_a), "property_id": str(s.property_a),
            "joining_date": now.date().isoformat(), "monthly_rent": 8000,
        })
        assert response.status_code == 200, response.text
    elif event.startswith("maintenance."):
        await s.db.tenant_assignments.insert_one({"organization_id": s.org_id, "tenant_id": str(s.resident),
            "property_id": str(s.property_a), "unit_id": str(s.unit_a), "is_active": True, "joining_date": now.date().isoformat()})
        response = await client.post("/api/v1/maintenance", headers=headers(s.account), json={
            "property_id": str(s.property_a), "unit_id": str(s.unit_a), "title": "Test issue", "description": "Water issue", "category": "plumbing",
        })
        assert response.status_code == 200, response.text
        if event == "maintenance.status_changed":
            request_id = response.json()["data"]["id"]
            response = await client.put(f"/api/v1/maintenance/{request_id}", headers=headers(s.owner), json={"status": "resolved"})
            assert response.status_code == 200
    elif event == "agreement.updated":
        response = await client.post("/api/v1/agreements", headers=headers(s.owner), json={
            "tenant_id": str(s.resident), "unit_id": str(s.unit_a), "property_id": str(s.property_a),
            "start_date": now.date().isoformat(), "end_date": (now + timedelta(days=365)).date().isoformat(), "monthly_rent": 8000, "security_deposit": 0,
        })
        assert response.status_code == 200, response.text
    elif event == "announcement.published":
        response = await client.post("/api/v1/announcements", headers=headers(s.owner), json={
            "title": "Service notice", "message": "Actual test notice", "target": "tenant", "tenant_id": str(s.resident), "send_whatsapp": True,
        })
        assert response.status_code == 200
    await drain_intents(s.db)
    sent = []
    def respond(request):
        sent.append(json.loads(request.content))
        return httpx.Response(202, json={"success": True, "request_id": f"event-{len(sent)}"})
    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(respond)) as http:
        while await process_delivery(s.db, config(), WhatsAppClient(http), utcnow()):
            pass
    expected = [body for body in sent if body["event"] == f"test.{event}"]
    assert len(expected) == 1, (event, sent, await s.db.whatsapp_outbox.find({"organization_id": s.org_id}).to_list(None))
    body = expected[0]
    assert body["external_tenant_id"] == s.external
    assert body["data"]["organization_id"] == s.org_id
    assert body["data"]["organization_name"] == "Rental test"
    assert not validate_data(event, body["data"])
    assert "password" not in json.dumps(body) and "api_key" not in json.dumps(body)


async def test_partial_then_full_payment_keeps_historical_confirmations_and_suppresses_paid_reminders(client, scenario):
    s = scenario
    partial = await record_payment(client, s, 3000)
    final = await record_payment(client, s, 5000)
    assert partial["pending_amount"] == 5000 and final["pending_amount"] == 0
    assert partial["receipt_number"] != final["receipt_number"]
    await drain_intents(s.db)
    seen = []
    def respond(request):
        seen.append(json.loads(request.content))
        return httpx.Response(202, json={"success": True, "request_id": f"payment-{len(seen)}"})
    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(respond)) as http:
        while await process_delivery(s.db, config(), WhatsAppClient(http), utcnow()):
            pass
    assert {(body["data"]["amount"], body["data"]["pending_amount"]) for body in seen} == {(3000, 5000), (5000, 0)}
    from app.services.whatsapp_events import schedule_daily
    from app.services.unit_occupancy import occupancy_today
    await s.db.organizations.update_one({"_id": s.org}, {"$set": {"settings.whatsapp_rent_notifications.delivery_time": "00:00"}})
    await s.db.rent_invoices.update_one({"_id": s.invoice}, {"$set": {"due_date": occupancy_today().isoformat()}})
    await schedule_daily(s.db, utcnow(), config())
    assert await s.db.whatsapp_outbox.count_documents({"organization_id": s.org_id, "event": {"$regex": r"^rent\.reminder\."}}) == 0


def test_contract_formats_reject_naive_invalid_dates_and_nonfinite_or_oversized_data():
    from pathlib import Path
    sample = json.loads((Path(__file__).parents[2] / 'docs/whatsapp-event-contracts.json').read_text())
    data = next(e['sample_envelope']['data'] for e in sample['events'] if e['event_name'] == 'rent.payment.review_required')
    for value in ('2026-12-16T04:00:00', '2026-02-31T04:00:00+00:00', 'invalid'):
        assert 'reported_at' in validate_data('rent.payment.review_required', {**data, 'reported_at': value})
    assert not validate_data('rent.payment.review_required', data)
    assert validate_data('rent.payment.review_required', {**data, 'amount': float('nan')})
    assert validate_data('rent.payment.review_required', {**data, 'resident_name': 'x' * 32768})


async def test_malformed_business_source_quarantines_instead_of_releasing_lease_forever(client, scenario):
    s = scenario
    await record_payment(client, s)
    await drain_intents(s.db)
    await s.db.organizations.update_one({'_id': s.org}, {'$unset': {'name': ''}})
    async def unexpected(*args): pytest.fail('Malformed source must not reach central platform')
    assert await process_delivery(s.db, config(), SimpleNamespace(submit=unexpected), utcnow())
    row = await s.db.whatsapp_outbox.find_one({'organization_id': s.org_id})
    assert row['state'] == 'failed' and row['reason'] == 'business_data_invalid'
    assert 'lease_token' not in row
