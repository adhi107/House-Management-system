"""Regression tests for zero-mapping dynamic WhatsApp discovery, compatibility, inheritance, and migration."""
from base64 import urlsafe_b64encode
from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4

from bson import ObjectId
import httpx
from pydantic import SecretStr
import pytest

from app.config.settings import settings
from app.services import whatsapp_client as wa_client
from app.services import whatsapp_credentials
from app.services.whatsapp_client import PLATFORM_BASE_URL, WhatsAppClient
from app.services.whatsapp_contracts import (
    EVENT_CATEGORIES,
    EVENT_CATALOG_META,
    analyze_discovered_events,
    local_schema,
    prepare_canonical_payload,
)
from app.services.whatsapp_credentials import (
    migrate_legacy_whatsapp_integrations,
    sync_due_integrations,
    sync_organization_events,
)
from app.services.whatsapp_delivery import process_delivery, track_delivery
from app.services.whatsapp_events import EVENT_FIELDS, drain_intents, schedule_daily
from app.utils.helpers import utcnow
from tests.test_multitenancy import client
from tests.test_whatsapp import config, headers, record_payment, scenario, setup_db


def _mock_platform(monkeypatch, handler):
    def factory():
        return httpx.AsyncClient(
            base_url=settings.WHATSAPP_API_BASE_URL,
            transport=httpx.MockTransport(handler),
        )

    monkeypatch.setattr(whatsapp_credentials, "platform_http", factory)
    monkeypatch.setattr(wa_client, "platform_http", factory)


def test_catalog_covers_all_sixteen_events_and_global_safety_default():
    assert set(EVENT_CATALOG_META.keys()) == set(EVENT_FIELDS.keys())
    assert len(EVENT_CATALOG_META) == 16
    assert set(EVENT_CATEGORIES) == {
        "Rent and payments",
        "Booking",
        "Resident onboarding",
        "Occupancy",
        "Maintenance",
        "Agreements",
        "Announcements",
    }
    scheduled = {k for k, v in EVENT_CATALOG_META.items() if v["execution_mode"] == "scheduled"}
    assert scheduled == {
        "rent.reminder.upcoming",
        "rent.reminder.due_today",
        "rent.reminder.overdue",
        "rent.reminder.follow_up",
    }
    assert settings.WHATSAPP_DELIVERY_ENABLED is False
    assert settings.WHATSAPP_SYNC_INTERVAL_SECONDS == 300


async def test_removed_manual_mapping_and_recommend_endpoints_stay_absent(client, scenario):
    s = scenario
    for method, url in (
        ("POST", f"/api/v1/super-admin/organizations/{s.org}/whatsapp/recommend"),
        ("POST", f"/api/v1/super-admin/organizations/{s.org}/whatsapp/rules"),
    ):
        resp = await client.request(method, url, headers=headers(s.admin), json={})
        assert resp.status_code in (404, 405)


async def test_org_create_automatically_discovers_validates_and_separates_readiness_from_live_delivery(
    client, scenario, monkeypatch,
):
    s = scenario
    monkeypatch.setattr(settings, "WHATSAPP_MASTER_KEY", SecretStr(urlsafe_b64encode(bytes(range(32))).decode()))
    code = "AUTO-" + uuid4().hex[:8].upper()
    secret = "auto-discover-secret"
    seen_calls: list[tuple[str, str, str]] = []

    def handler(request):
        seen_calls.append((request.method, request.url.path, request.url.params.get("external_tenant_id", "")))
        assert request.headers["Authorization"] == f"Bearer {secret}"
        if request.url.path.endswith("/status"):
            return httpx.Response(200, json={
                "success": True,
                "available": True,
                "whatsapp_enabled": True,
                "whatsapp_configured": True,
                "external_tenant_id": code,
            })
        if request.url.path.endswith("/events"):
            return httpx.Response(200, json={
                "success": True,
                "events": [
                    {
                        "event_name": "rent.payment.confirmed",
                        "pinned_version": 2,
                        "workflow_status": "published",
                        "input_schema": local_schema("rent.payment.confirmed"),
                    },
                    {
                        "event_name": "custom.display.invoice",
                        "source_event": "rent.invoice.updated",
                        "pinned_version": 1,
                        "workflow_active": True,
                        "input_schema": {
                            "type": "object",
                            "properties": {
                                "tenant_name": {"type": "string"},
                                "invoice_number": {"type": "string"},
                                "pending_amount": {"type": "number"},
                                "change": {"type": "string", "enum": ["issued", "revised"]},
                            },
                            "required": ["tenant_name", "invoice_number", "pending_amount", "change"],
                            "additionalProperties": False,
                        },
                    },
                ],
            })
        pytest.fail(f"Unexpected path: {request.url.path}")

    _mock_platform(monkeypatch, handler)
    org_id = None
    try:
        res = await client.post("/api/v1/super-admin/organizations", headers=headers(s.admin), json={
            "name": "Auto Discovery Hostel",
            "organization_code": code.lower(),
            "whatsapp_api_key": secret,
            "settings": {"feature_whatsapp": True},
        })
        assert res.status_code == 200, res.text
        org_id = res.json()["data"]["id"]
        assert any(path.endswith("/status") and ext == code for _, path, ext in seen_calls)
        assert any(path.endswith("/events") and ext == code for _, path, ext in seen_calls)

        detail = await client.get(f"/api/v1/super-admin/organizations/{org_id}/whatsapp", headers=headers(s.admin))
        assert detail.status_code == 200
        body = detail.json()
        assert secret not in detail.text
        readiness = body["readiness"]
        assert readiness["integration_status"] == "ready"
        assert readiness["discovered_count"] == 2
        assert readiness["compatible_count"] == 2
        assert readiness["incompatible_count"] == 0
        assert readiness["verified"] is True
        assert readiness["global_delivery_enabled"] is False
        assert readiness["live_delivery_ready"] is False

        registry = {item["canonical_event"]: item for item in body["data"]["event_registry"]}
        assert registry["rent.payment.confirmed"]["discovered_event"] == "rent.payment.confirmed"
        assert registry["rent.invoice.updated"]["discovered_event"] == "custom.display.invoice"
        assert registry["rent.invoice.updated"]["resolution_method"] == "canonical_identifier"
    finally:
        if org_id:
            await s.db.whatsapp_integrations.delete_one({"_id": org_id})
            await s.db.audit_logs.delete_many({"organization_id": org_id})
            await s.db.organizations.delete_one({"_id": ObjectId(org_id)})


def test_deterministic_resolution_rejects_unknown_and_ambiguous_events_and_diagnoses_missing_required():
    # Exact match, canonical source_event match, missing required/conditional fields,
    # workflow disabled/draft, unknown event, and ambiguous collision.
    discovered = [
        {
            "event_name": "rent.payment.confirmed",
            "pinned_version": 1,
            "workflow_status": "published",
            "input_schema": {
                "type": "object",
                "properties": {
                    "resident_outstanding_amount": {"type": "number"},
                    "transaction_reference": {"type": "string"},
                },
                "required": ["resident_outstanding_amount", "transaction_reference"],
                "additionalProperties": False,
            },
        },
        {
            "event_name": "maintenance.alias.one",
            "source_event": "maintenance.status_changed",
            "pinned_version": 1,
            "input_schema": {"type": "object", "properties": {"status": {"type": "string"}}, "required": ["status"]},
        },
        {
            "event_name": "maintenance.alias.two",
            "canonical_event": "maintenance.status_changed",
            "pinned_version": 1,
            "input_schema": {"type": "object", "properties": {"status": {"type": "string"}}, "required": ["status"]},
        },
        {
            "event_name": "central.brand_new_unrecognized_event",
            "pinned_version": 1,
            "input_schema": {"type": "object", "properties": {"foo": {"type": "string"}}, "required": ["foo"]},
        },
        {
            "event_name": "rent.reminder.upcoming",
            "pinned_version": 1,
            "workflow_status": "published",
            "input_schema": {
                "type": "object",
                "properties": {
                    "tenant_name": {"type": "string"},
                    "due_date": {"type": "string", "format": "date"},
                    "pending_amount": {"type": "number"},
                    "optional_custom_field_not_in_catalog": {"type": "string"},
                },
                "required": ["tenant_name", "due_date", "pending_amount"],
                "additionalProperties": False,
            },
        },
        {
            "event_name": "rent.reminder.overdue",
            "pinned_version": 1,
            "enabled": False,
            "input_schema": local_schema("rent.reminder.overdue"),
        },
    ]

    result = analyze_discovered_events(discovered)
    by_central = {item["discovered_event"]: item for item in result["discovered_analysis"]}

    # transaction_reference is conditional on rent.payment.confirmed (e.g. cash payment has no UTR) -> incompatible!
    assert by_central["rent.payment.confirmed"]["compatible"] is False
    assert "transaction_reference" in by_central["rent.payment.confirmed"]["incompatible_fields"]

    # Two central events resolve to maintenance.status_changed -> ambiguous conflict!
    assert by_central["maintenance.alias.one"]["compatibility_status"] == "ambiguous"
    assert by_central["maintenance.alias.two"]["compatibility_status"] == "ambiguous"

    # Unrecognized central event with no canonical identifier -> unsupported!
    assert by_central["central.brand_new_unrecognized_event"]["compatibility_status"] == "unsupported"
    assert by_central["central.brand_new_unrecognized_event"]["canonical_event"] is None

    # Optional field missing in central schema requirement does not break compatibility,
    # whereas required unknown central field DOES fail compatibility; disabled event is unavailable.
    assert by_central["rent.reminder.upcoming"]["compatible"] is True
    assert by_central["rent.reminder.overdue"]["available"] is False
    assert by_central["rent.reminder.overdue"]["compatible"] is False
    assert result["counts"]["ambiguous"] == 2
    assert result["counts"]["unsupported"] == 1
    assert result["counts"]["compatible"] == 1


async def test_two_organizations_different_authorized_events_and_dynamic_template_evolution(
    client, scenario, monkeypatch,
):
    """Org A & Org B run different authorized event sets on the same backend; template variable updates need zero code."""
    s = scenario
    monkeypatch.setattr(settings, "WHATSAPP_MASTER_KEY", SecretStr(urlsafe_b64encode(bytes(range(32))).decode()))

    # Create Organization B with completely different event set
    org_b = ObjectId()
    owner_b = ObjectId()
    prop_b = ObjectId()
    unit_b = ObjectId()
    tenant_b = ObjectId()
    inv_b = ObjectId()
    org_b_id = str(org_b)
    code_b = "ORGB-" + uuid4().hex[:8].upper()
    now = utcnow()

    await s.db.organizations.insert_one({
        "_id": org_b, "name": "Apex CoLiving B", "organization_code": code_b,
        "status": "active", "owner_user_id": str(owner_b),
        "settings": {"feature_whatsapp": True, "rent_grace_period_days": 5},
    })
    await s.db.users.insert_one({
        "_id": owner_b, "organization_id": org_b_id,
        "email": f"ownerb-{code_b}@example.com", "role": "owner", "phone": "+919100000011",
    })
    await s.db.properties.insert_one({
        "_id": prop_b, "organization_id": org_b_id, "name": "Apex Hostel B",
        "property_type": "hostel", "whatsapp_preference": "inherit", "whatsapp_enabled": True,
    })
    await s.db.units.insert_one({
        "_id": unit_b, "organization_id": org_b_id, "property_id": str(prop_b),
        "unit_number": "205-A", "room_number": "205", "bed_number": 1,
    })
    await s.db.tenants.insert_one({
        "_id": tenant_b, "organization_id": org_b_id, "full_name": "Ramesh", "phone": "9100000012",
    })
    await s.db.whatsapp_recipients.insert_one({
        "organization_id": org_b_id, "role": "tenant", "recipient_id": str(tenant_b),
        "phone": "+919100000012", "enabled": True,
    })
    await s.db.rent_invoices.insert_one({
        "_id": inv_b, "organization_id": org_b_id, "tenant_id": str(tenant_b), "unit_id": str(unit_b),
        "property_id": str(prop_b), "invoice_number": "INV-B1", "billing_month": "2026-12",
        "due_date": "2026-12-20", "total_amount": 7000, "paid_amount": 0, "pending_amount": 7000,
        "status": "pending", "created_at": now,
    })

    try:
        # Prepare credentials & event catalogs per external_tenant_id
        ext_a = s.external
        await s.db.whatsapp_integrations.update_one(
            {"_id": s.org_id},
            {"$unset": {"event_registry": "", "sync_expires_at": "", "events": ""}, "$set": {"verified": False, "sync_needed": True}},
        )
        await s.db.whatsapp_integrations.insert_one({
            "_id": org_b_id, "external_tenant_id": code_b,
            "encrypted_api_key": whatsapp_credentials._encrypt("secret-b", org_b_id, code_b),
            "credential_version": "v1", "verified": False, "sync_needed": True,
        })

        # Template schema for Org B evolves dynamically (subset + canonical display fields with additionalProperties:false)
        org_a_events = [
            {"event_name": "rent.reminder.upcoming", "pinned_version": 1, "input_schema": local_schema("rent.reminder.upcoming")},
            {"event_name": "rent.payment.confirmed", "pinned_version": 1, "input_schema": local_schema("rent.payment.confirmed")},
        ]
        org_b_events = [
            {
                "event_name": "apex.payment.receipt.v3",
                "source_event": "rent.payment.confirmed",
                "pinned_version": 3,
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "tenant_name": {"type": "string"},
                        "property_name": {"type": "string"},
                        "room_number": {"type": "string"},
                        "invoice_number": {"type": "string"},
                        "receipt_number": {"type": "string"},
                        "amount": {"type": "number"},
                        "pending_amount": {"type": "number"},
                        "resident_outstanding_amount": {"type": "number"},
                    },
                    "required": ["tenant_name", "property_name", "receipt_number", "amount", "pending_amount"],
                    "additionalProperties": False,
                },
            },
        ]

        posts: list[dict] = []

        def handler(request):
            tenant_param = request.url.params.get("external_tenant_id")
            if request.method == "GET" and request.url.path.endswith("/status"):
                return httpx.Response(200, json={
                    "success": True, "available": True, "whatsapp_enabled": True, "whatsapp_configured": True,
                    "external_tenant_id": tenant_param,
                })
            if request.method == "GET" and request.url.path.endswith("/events"):
                return httpx.Response(200, json={
                    "success": True,
                    "events": org_a_events if tenant_param == ext_a else org_b_events,
                })
            if request.method == "POST" and request.url.path.endswith("/events"):
                body = json.loads(request.content)
                posts.append(body)
                return httpx.Response(202, json={"success": True, "request_id": f"req_{len(posts)}"})
            pytest.fail(f"Unexpected request {request.method} {request.url}")

        async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(handler)) as http:
            bot = WhatsAppClient(http)
            res_a = await sync_organization_events(s.db, s.org_id, client=bot, force=True, now=now)
            res_b = await sync_organization_events(s.db, org_b_id, client=bot, force=True, now=now)
            assert res_a["integration_status"] == "ready"
            assert res_b["integration_status"] == "ready"

            # Record payments on both Org A and Org B
            await record_payment(client, s, 2000)
            pay_b = await client.post("/api/v1/rent/payments", headers=headers(owner_b), json={
                "invoice_id": str(inv_b), "amount": 2000, "payment_method": "upi", "transaction_reference": "UTR123",
            })
            assert pay_b.status_code == 201, pay_b.text
            await drain_intents(s.db)

            while await process_delivery(s.db, config(), bot, utcnow()):
                pass

            assert len(posts) == 2
            by_tenant = {p["external_tenant_id"]: p for p in posts}
            # Org A dispatches to rent.payment.confirmed
            assert by_tenant[ext_a]["event"] == "rent.payment.confirmed"
            # Org B dispatches to central template-updated apex.payment.receipt.v3 with canonical fields & strict additionalProperties:false projection
            assert by_tenant[code_b]["event"] == "apex.payment.receipt.v3"
            assert set(by_tenant[code_b]["data"].keys()) <= {
                "amount",
                "invoice_number",
                "pending_amount",
                "property_name",
                "receipt_number",
                "resident_outstanding_amount",
                "room_number",
                "tenant_name",
            }
            assert by_tenant[code_b]["data"] == {
                "amount": 2000.0,
                "invoice_number": "INV-B1",
                "pending_amount": 5000.0,
                "property_name": "Apex Hostel B",
                "receipt_number": by_tenant[code_b]["data"]["receipt_number"],
                "resident_outstanding_amount": 5000.0,
                "room_number": "205",
                "tenant_name": "Ramesh",
            }
            # Ensure cross-organization isolation in recipient & delivery history queries
            assert (await s.db.whatsapp_outbox.count_documents({"organization_id": org_b_id, "state": "accepted"})) == 1
            hist_b = await client.get("/api/v1/whatsapp/deliveries", headers=headers(owner_b))
            assert hist_b.status_code == 200
            assert len(hist_b.json()["data"]) == 1
            assert hist_b.json()["data"][0]["central_event"] == "apex.payment.receipt.v3"
            hist_a = await client.get("/api/v1/whatsapp/deliveries", headers=headers(s.owner))
            assert hist_a.status_code == 200
            assert [r["central_event"] for r in hist_a.json()["data"]] == ["rent.payment.confirmed"]

            # Now central adds a new supported event (rent.invoice.updated) and disables rent.payment.confirmed for Org A
            org_a_events.clear()
            org_a_events.append({
                "event_name": "rent.invoice.updated",
                "pinned_version": 1,
                "input_schema": local_schema("rent.invoice.updated"),
            })
            # Simulate expiry & periodic sync_due_integrations picking up central changes automatically
            await s.db.whatsapp_integrations.update_one(
                {"_id": s.org_id},
                {"$set": {"sync_expires_at": now - timedelta(seconds=1)}},
            )
            synced_count = await sync_due_integrations(s.db, config(), bot, now=now + timedelta(minutes=6))
            assert synced_count >= 1
            refreshed_a = await s.db.whatsapp_integrations.find_one({"_id": s.org_id})
            assert "rent.invoice.updated" in (refreshed_a or {}).get("events", {})

            # New rent.payment.confirmed submission must be suppressed safely now that it was removed centrally
            await record_payment(client, s, 500)
            await drain_intents(s.db)
            while await process_delivery(s.db, config(), bot, utcnow()):
                pass
            suppressed = await s.db.whatsapp_outbox.find_one({
                "organization_id": s.org_id, "state": "suppressed", "reason": "integration_unverified",
            })
            assert suppressed is not None

            # Previously accepted Org B request remains trackable even if event is later disabled centrally
            org_b_events.clear()
            await sync_organization_events(s.db, org_b_id, client=bot, force=True, now=utcnow())
            accepted_row = await s.db.whatsapp_outbox.find_one({"organization_id": org_b_id, "state": "accepted"})
            assert accepted_row is not None
    finally:
        for col in ("users", "properties", "units", "tenants", "whatsapp_outbox", "whatsapp_recipients", "rent_invoices", "payments", "notifications"):
            await s.db[col].delete_many({"organization_id": org_b_id})
        await s.db.whatsapp_integrations.delete_one({"_id": org_b_id})
        await s.db.organizations.delete_one({"_id": org_b})


async def test_org_and_property_inheritance_opt_outs_and_legacy_ambiguity(client, scenario, monkeypatch):
    s = scenario

    def central_ok(request):
        if request.url.path.endswith("/status"):
            return httpx.Response(200, json={
                "success": True, "available": True, "whatsapp_enabled": True, "whatsapp_configured": True,
                "external_tenant_id": s.external,
            })
        return httpx.Response(200, json={
            "success": True,
            "events": [{"event_name": "rent.payment.confirmed", "pinned_version": 1, "input_schema": local_schema("rent.payment.confirmed")}],
        })

    _mock_platform(monkeypatch, central_ok)
    # Scenario seeded property_a (whatsapp_enabled: True) and property_b (whatsapp_enabled: False without whatsapp_preference)
    listed = await client.get("/api/v1/properties", headers=headers(s.owner))
    assert listed.status_code == 200
    assert listed.json()["org_whatsapp_enabled"] is True
    by_name = {p["name"]: p for p in listed.json()["data"]}
    assert by_name["Apartment"]["whatsapp_enabled"] is True
    assert by_name["Apartment"]["whatsapp_preference"] == "inherit"
    # Legacy property_b with whatsapp_enabled: False preserves opt-out AND flags legacy ambiguity
    assert by_name["Hostel"]["whatsapp_enabled"] is False
    assert by_name["Hostel"]["whatsapp_preference"] == "disabled"
    assert by_name["Hostel"]["whatsapp_legacy_ambiguous"] is True

    # Newly created property without explicit opt-out inherits organization ON automatically
    created_id = None
    try:
        created = await client.post("/api/v1/properties", headers=headers(s.owner), json={
            "name": "Inherited Annex",
            "property_type": "apartment",
            "address": "10 Main Rd",
            "city": "Hyderabad",
            "state": "Telangana",
            "pincode": "500081",
            "total_floors": 2,
        })
        assert created.status_code == 201, created.text
        created_data = created.json()["data"]
        created_id = created_data["id"]
        assert created_data["whatsapp_preference"] == "inherit"
        assert created_data["whatsapp_enabled"] is True

        # Turn organization OFF -> all properties report effective whatsapp_enabled=False, and owner cannot enable property
        assert (await client.put(
            f"/api/v1/super-admin/organizations/{s.org}",
            headers=headers(s.admin),
            json={"settings": {"feature_whatsapp": False}},
        )).status_code == 200

        blocked = await client.put(
            f"/api/v1/properties/{created_id}",
            headers=headers(s.owner),
            json={"whatsapp_enabled": True},
        )
        assert blocked.status_code == 422

        listed_off = await client.get("/api/v1/properties", headers=headers(s.owner))
        assert listed_off.json()["org_whatsapp_enabled"] is False
        off_by_id = {p["id"]: p for p in listed_off.json()["data"]}
        assert off_by_id[created_id]["whatsapp_enabled"] is False
        assert off_by_id[created_id]["whatsapp_preference"] == "inherit"

        # Turn organization BACK ON -> Inherited Annex returns to ON automatically, Hostel explicit opt-out remains OFF!
        assert (await client.put(
            f"/api/v1/super-admin/organizations/{s.org}",
            headers=headers(s.admin),
            json={"settings": {"feature_whatsapp": True}},
        )).status_code == 200

        listed_on = await client.get("/api/v1/properties", headers=headers(s.owner))
        on_by_id = {p["id"]: p for p in listed_on.json()["data"]}
        assert on_by_id[created_id]["whatsapp_enabled"] is True
        assert on_by_id[str(s.property_b)]["whatsapp_enabled"] is False
    finally:
        if created_id:
            await s.db.properties.delete_one({"_id": ObjectId(created_id)})


async def test_legacy_migration_handles_canonical_and_manual_review_without_resending_history(
    client, scenario, monkeypatch,
):
    s = scenario
    now = utcnow()
    # Seed an already-accepted historical outbox record that must never be resent during migration
    hist_id = f"hist-{uuid4().hex}"
    await s.db.whatsapp_outbox.insert_one({
        "_id": hist_id,
        "organization_id": s.org_id,
        "event": "rent.payment.confirmed",
        "state": "accepted",
        "request_id": "hist-req-1",
        "available_at": now - timedelta(days=2),
        "created_at": now - timedelta(days=2),
    })

    # Case 1: Legacy integration with custom display event name lacking canonical identifier -> manual_review_required
    def custom_only(request):
        if request.url.path.endswith("/status"):
            return httpx.Response(200, json={
                "success": True, "available": True, "whatsapp_enabled": True, "whatsapp_configured": True,
                "external_tenant_id": s.external,
            })
        return httpx.Response(200, json={
            "success": True,
            "events": [{"event_name": "platform.payment", "pinned_version": 1, "input_schema": local_schema("rent.payment.confirmed")}],
        })

    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(custom_only)) as http:
        mig_report = await migrate_legacy_whatsapp_integrations(s.db)
        assert mig_report["migrated_integrations"] >= 1
        await sync_organization_events(s.db, s.org_id, client=WhatsAppClient(http), force=True, now=now)
        doc = await s.db.whatsapp_integrations.find_one({"_id": s.org_id})
        assert doc["migration_status"] == "manual_review_required"
        assert "platform.payment" in doc["legacy_events"].values()

    # Case 2: Central exposes canonical source_event -> automatic migration succeeds cleanly without manual rules
    def with_canonical(request):
        if request.url.path.endswith("/status"):
            return httpx.Response(200, json={
                "success": True, "available": True, "whatsapp_enabled": True, "whatsapp_configured": True,
                "external_tenant_id": s.external,
            })
        return httpx.Response(200, json={
            "success": True,
            "events": [
                {"event_name": "platform.payment", "source_event": "rent.payment.confirmed", "pinned_version": 1, "input_schema": local_schema("rent.payment.confirmed")},
                {"event_name": "platform.review", "source_event": "rent.payment.review_required", "pinned_version": 1, "input_schema": local_schema("rent.payment.review_required")},
                {"event_name": "platform.reject", "source_event": "rent.payment.not_verified", "pinned_version": 1, "input_schema": local_schema("rent.payment.not_verified")},
                {"event_name": "platform.due", "source_event": "rent.reminder.due_today", "pinned_version": 1, "input_schema": local_schema("rent.reminder.due_today")},
                {"event_name": "platform.notice", "source_event": "announcement.published", "pinned_version": 1, "input_schema": local_schema("announcement.published")},
            ],
        })

    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(with_canonical)) as http:
        await s.db.whatsapp_integrations.update_one({"_id": s.org_id}, {"$unset": {"migration_status": ""}})
        await sync_organization_events(s.db, s.org_id, client=WhatsAppClient(http), force=True, now=now)
        doc2 = await s.db.whatsapp_integrations.find_one({"_id": s.org_id})
        assert doc2["migration_status"] == "migrated"
        assert doc2["integration_status"] == "ready"
        assert len(doc2["event_registry"]) == 5
        # Historical accepted outbox row was not queued/re-triggered
        hist_after = await s.db.whatsapp_outbox.find_one({"_id": hist_id})
        assert hist_after["state"] == "accepted" and hist_after["request_id"] == "hist-req-1"


async def test_business_operations_succeed_even_when_central_platform_is_unavailable(client, scenario, monkeypatch):
    s = scenario
    monkeypatch.setattr(settings, "WHATSAPP_MASTER_KEY", SecretStr(urlsafe_b64encode(bytes(range(32))).decode()))

    def down(request):
        raise httpx.ConnectError("Central platform offline", request=request)

    _mock_platform(monkeypatch, down)

    # Disconnecting central platform fails sync safely without blocking payment recording
    sync_result = await sync_organization_events(s.db, s.org_id, force=True)
    assert sync_result["integration_status"] == "central_platform_unavailable"

    payment = await record_payment(client, s, 1000)
    assert payment["pending_amount"] == 7000


def test_prepare_canonical_payload_omits_optional_none_and_never_fabricates_values():
    data = {
        "organization_id": "org-1",
        "organization_name": "Apex",
        "property_id": "prop-1",
        "property_name": "Apex Hostel",
        "unit_id": "unit-1",
        "unit_label": "205",
        "tenant_id": "ten-1",
        "tenant_name": "Ramesh",
        "payment_id": "pay-1",
        "receipt_number": "REC-1",
        "amount": 2000.0,
        "pending_amount": 5000.0,
        # Optional transaction_reference intentionally absent/None
        "transaction_reference": None,
    }
    schema = {
        "type": "object",
        "properties": {
            "tenant_name": {"type": "string"},
            "property_name": {"type": "string"},
            "amount": {"type": "number"},
            "pending_amount": {"type": "number"},
            "transaction_reference": {"type": "string"},
        },
        "required": ["tenant_name", "property_name", "amount", "pending_amount"],
        "additionalProperties": False,
    }
    payload, errors = prepare_canonical_payload("rent.payment.confirmed", data, schema)
    assert not errors
    assert "transaction_reference" not in payload
    assert payload == {
        "amount": 2000.0,
        "pending_amount": 5000.0,
        "property_name": "Apex Hostel",
        "tenant_name": "Ramesh",
    }

    # If central schema makes absent field required, validator flags it cleanly without inventing a value
    strict_schema = {**schema, "required": [*schema["required"], "transaction_reference"]}
    payload2, errors2 = prepare_canonical_payload("rent.payment.confirmed", data, strict_schema)
    assert "transaction_reference" not in payload2
    assert errors2 == ["$data"]


async def test_central_customer_name_and_distinct_payment_vs_reminder_amount_and_duplicate_rules(client, scenario):
    s = scenario
    now = utcnow()
    # Seed legacy integration with 6 notification_rules (including duplicate rent.payment.confirmed)
    # and all 5 canonical central events whose schema requires customer_name and includes amount.
    fee_schema = {
        "required": ["customer_name"],
        "properties": {
            "customer_name": {"type": "string"},
            "amount": {"type": "number"},
        },
    }
    discovered_events = [
        {
            "event_name": ev_name,
            "workflow_id": "wf_fee",
            "workflow_name": "Fee Management External Event Workflow",
            "pinned_version": None,
            "input_schema": fee_schema,
        }
        for ev_name in (
            "rent.payment.confirmed",
            "rent.reminder.upcoming",
            "rent.reminder.due_today",
            "rent.reminder.overdue",
            "rent.reminder.follow_up",
        )
    ]
    await s.db.whatsapp_integrations.update_one(
        {"_id": s.org_id},
        {
            "$unset": {"integration_status": "", "event_registry": "", "sync_expires_at": ""},
            "$set": {
                "enabled_events": {
                    "rent.payment.confirmed": True,
                    "rent.reminder.upcoming": True,
                    "rent.reminder.due_today": True,
                    "rent.reminder.overdue": False,
                    "rent.reminder.follow_up": False,
                },
                "notification_rules": [
                    {"id": "dup_1", "trigger": "rent.payment.confirmed", "central_event": "rent.payment.confirmed", "enabled": True},
                    {"id": "dup_2", "trigger": "rent.payment.confirmed", "central_event": "rent.payment.confirmed", "enabled": False},
                    {"id": "rem_1", "trigger": "rent.reminder.due_today", "central_event": "rent.reminder.due_today", "enabled": True},
                ],
            },
        },
    )

    posts: list[dict] = []

    def handler(request):
        if request.method == "GET" and request.url.path.endswith("/status"):
            return httpx.Response(200, json={
                "success": True, "available": True, "whatsapp_enabled": True, "whatsapp_configured": True,
                "external_tenant_id": s.external,
            })
        if request.method == "GET" and request.url.path.endswith("/events"):
            return httpx.Response(200, json={"success": True, "events": discovered_events})
        if request.method == "POST" and request.url.path.endswith("/events"):
            body = json.loads(request.content)
            posts.append(body)
            return httpx.Response(202, json={"success": True, "request_id": f"req_{len(posts)}"})
        pytest.fail(f"Unexpected request {request.method} {request.url}")

    # Migrate legacy duplicate rules -> archived in legacy_notification_rules and stripped from active notification_rules
    mig = await migrate_legacy_whatsapp_integrations(s.db)
    assert mig["migrated_integrations"] >= 1
    migrated_doc = await s.db.whatsapp_integrations.find_one({"_id": s.org_id})
    assert "notification_rules" not in migrated_doc
    assert len(migrated_doc["legacy_notification_rules"]) == 3

    async with httpx.AsyncClient(base_url=PLATFORM_BASE_URL, transport=httpx.MockTransport(handler)) as http:
        bot = WhatsAppClient(http)
        readiness = await sync_organization_events(s.db, s.org_id, client=bot, force=True, now=now)
        assert readiness["integration_status"] == "ready"
        assert readiness["discovered_count"] == 5
        assert readiness["compatible_count"] == 5
        assert readiness["incompatible_count"] == 0

        # Record partial payment (3000 paid out of 8000 -> 5000 remaining pending_amount)
        await record_payment(client, s, 3000)
        await drain_intents(s.db)
        assert await s.db.whatsapp_outbox.count_documents({"organization_id": s.org_id, "event": "rent.payment.confirmed"}) == 1

        while await process_delivery(s.db, config(), bot, utcnow()):
            pass

        # Payment confirmation must send customer_name="Asha", actual payment amount=3000.0,
        # pending_amount=5000.0, unit_label, property_name, invoice_number, receipt_number,
        # and other authorized canonical fields when additionalProperties is permitted.
        assert len(posts) == 1
        payment_post = posts[0]
        assert payment_post["event"] == "rent.payment.confirmed"
        assert payment_post["data"]["customer_name"] == "Asha"
        assert payment_post["data"]["amount"] == 3000.0
        assert payment_post["data"]["pending_amount"] == 5000.0
        assert payment_post["data"]["outstanding_amount"] == 5000.0
        assert payment_post["data"]["unit_label"] == "204"
        assert payment_post["data"]["property_name"] == "Apartment"
        assert payment_post["data"]["invoice_number"] == "INV-WA"
        assert payment_post["data"]["payment_method"] == "cash"
        assert "receipt_number" in payment_post["data"]
        assert "owner_phone" not in payment_post["data"] and "owner_email" not in payment_post["data"]

        # Trigger due_today reminder -> must send customer_name="Asha" and outstanding amount=5000.0
        from app.services.unit_occupancy import INDIA_TIME
        due_today_iso = now.astimezone(INDIA_TIME).date().isoformat()
        await s.db.organizations.update_one(
            {"_id": s.org},
            {"$set": {"settings.whatsapp_rent_notifications": {
                "delivery_time": "00:00",
                "upcoming": {"enabled": True, "days": 3},
                "due_today": {"enabled": True},
                "overdue": {"enabled": False, "days": 2},
                "follow_up": {"enabled": False, "days": 5},
                "payment_confirmation": True,
            }}},
        )
        await s.db.rent_invoices.update_one({"_id": s.invoice}, {"$set": {"due_date": due_today_iso}})
        await s.db.whatsapp_outbox.delete_many({"organization_id": s.org_id})
        await schedule_daily(s.db, now + timedelta(minutes=1), config())
        while await process_delivery(s.db, config(), bot, now + timedelta(minutes=1)):
            pass

        reminder_posts = [p for p in posts if p["event"] == "rent.reminder.due_today"]
        assert len(reminder_posts) == 1
        assert reminder_posts[0]["data"]["customer_name"] == "Asha"
        assert reminder_posts[0]["data"]["amount"] == 5000.0
        assert reminder_posts[0]["data"]["pending_amount"] == 5000.0
        assert reminder_posts[0]["data"]["unit_label"] == "204"
        assert reminder_posts[0]["data"]["property_name"] == "Apartment"
        assert reminder_posts[0]["data"]["invoice_number"] == "INV-WA"
        assert reminder_posts[0]["data"]["organization_name"] == "Rental test"

        # Toggling an event via PUT .../whatsapp syncs enabled_events and rent_notifications bidirectionally
        toggle_res = await client.put(
            f"/api/v1/super-admin/organizations/{s.org}/whatsapp",
            headers=headers(s.admin),
            json={"enabled_events": {"rent.payment.confirmed": False, "rent.reminder.upcoming": True}},
        )
        assert toggle_res.status_code == 200
        updated_org = await s.db.organizations.find_one({"_id": s.org})
        assert updated_org["settings"]["whatsapp_rent_notifications"]["payment_confirmation"] is False
        assert updated_org["settings"]["whatsapp_rent_notifications"]["upcoming"]["enabled"] is True
