"""Revalidate and deliver queued WhatsApp events with a leased MongoDB worker."""
import asyncio
from datetime import datetime, timedelta
from hashlib import sha256
import json
import logging
import re
from uuid import uuid4

from bson import ObjectId
import httpx
from pymongo import ReturnDocument

from app.services.rent_payment_operations import recover_rent_payments
from app.services.whatsapp_client import PlatformError, WhatsAppClient, platform_http
from app.services.whatsapp_credentials import resolve_credential
from app.services.unit_occupancy import INDIA_TIME
from app.services.whatsapp_events import (
    drain_intents, payment_under_review, rent_notification_policy, schedule_daily,
    schedule_ready_bookings, scheduled_reminder_time, utc,
)
from app.services.whatsapp_payloads import business_data, scoped
from app.utils.helpers import utcnow

logger = logging.getLogger(__name__)
LEASE = timedelta(minutes=2)
MAX_AGE = timedelta(days=1)
MAX_ATTEMPTS = 6
TERMINAL_DELIVERY = ("delivered", "read", "failed")


def normalize_phone(value):
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not re.fullmatch(r"\+?[0-9\s().-]+", value):
        return None
    digits = re.sub(r"\D", "", value)
    if len(digits) == 10 and not value.startswith("+"):
        digits = "91" + digits
    if not re.fullmatch(r"[1-9][0-9]{7,14}", digits):
        return None
    return "+" + digits


async def recipient_phone(db, row, source, org):
    role, recipient, org_id = row["role"], row["recipient_id"], row["organization_id"]
    if role == "applicant":
        if row["source"] != "room_bookings" or recipient != row["source_id"]:
            return None
        record = source
    elif role == "owner":
        expected = source.get("owner_id") if row["source"] == "room_bookings" else org.get("owner_user_id")
        if recipient != expected or not ObjectId.is_valid(recipient):
            return None
        organizations = [org_id, None] if recipient == org.get("owner_user_id") else [org_id]
        record = await db.users.find_one({
            "_id": ObjectId(recipient), "role": "owner", "is_active": {"$ne": False},
            "organization_id": {"$in": organizations},
        })
    else:
        source_resident = row["source_id"] if row["source"] == "tenants" else source.get("tenant_id")
        if row["source"] != "announcements" and source_resident != recipient:
            return None
        record = await scoped(db, "tenants", org_id, recipient)
    phone = normalize_phone((record or {}).get("phone"))
    if not phone or (record or {}).get("is_active") is False:
        return None
    opted_in = await db.whatsapp_recipients.find_one({
        "organization_id": org_id, "role": role, "recipient_id": recipient,
        "phone": phone, "enabled": True,
    }, {"_id": 1})
    return phone if opted_in else None


async def property_context(db, row, source):
    org_id = row["organization_id"]
    prop_id, unit_id = row.get("property_id"), row.get("unit_id")
    if row["source"] in ("tenants", "announcements"):
        query = {"organization_id": org_id, "tenant_id": row["recipient_id"], "is_active": True}
        assignment = await db.tenant_assignments.find_one({**query, "unit_id": unit_id}) if unit_id else None
        if not assignment:
            has_assignment = await db.tenant_assignments.find_one(query, {"_id": 1})
            if row["source"] == "announcements" and (unit_id or has_assignment):
                return None, "assignment_changed"
            if row["source"] == "tenants":
                booking = await scoped(db, "room_bookings", org_id, row["context"].get("booking_id"))
                if unit_id and (not booking or booking.get("onboarded_tenant_id") != row["recipient_id"]
                                or booking.get("unit_id") != unit_id or booking.get("status") != "confirmed"
                                or has_assignment):
                    return None, "assignment_changed"
                if not unit_id and has_assignment:
                    return None, "assignment_changed"
        elif assignment.get("property_id") != prop_id:
            return None, "assignment_changed"
    elif row["stage"].startswith("transfer_"):
        transfer = source.get("room_transfer") or {}
        if transfer.get("property_id") != prop_id or transfer.get("unit_id") != unit_id:
            return None, "source_scope_changed"
        if source.get("property_id") != prop_id:
            origin = await scoped(db, "properties", org_id, source.get("property_id"))
            if not origin or origin.get("whatsapp_enabled") is not True:
                return None, "source_property_disabled"
    elif row["source"] == "maintenance_requests":
        if source.get("unit_id") != unit_id:
            return None, "source_scope_changed"
        unit = await scoped(db, "units", org_id, unit_id)
        if not unit:
            return None, "unit_missing"
        prop_id = unit["property_id"]
    elif source.get("property_id") != prop_id or source.get("unit_id") != unit_id:
        return None, "source_scope_changed"

    data = {"organization_id": org_id, "property_id": prop_id, "unit_id": unit_id}
    if not prop_id and not unit_id and row["source"] in ("tenants", "announcements"):
        return data, None
    prop = await scoped(db, "properties", org_id, prop_id)
    if not prop or prop.get("whatsapp_enabled") is not True:
        return data, "property_disabled"
    unit = await scoped(db, "units", org_id, unit_id)
    if not unit or unit.get("property_id") != prop_id:
        return data, "unit_scope_mismatch"
    label = unit.get("unit_number")
    if unit.get("room_number") and unit.get("bed_number"):
        label = f"{unit['room_number']} / {unit['bed_number']}"
    return {**data, "property_name": prop["name"], "unit_label": label}, None


async def delivery_context(db, row, now):
    org_id = row["organization_id"]
    org = await db.organizations.find_one({"_id": ObjectId(org_id)}) if ObjectId.is_valid(org_id) else None
    if not org or (org.get("settings") or {}).get("feature_whatsapp") is not True:
        return None, None, "organization_disabled", None
    if org.get("status") not in (None, "active"):
        return None, None, "organization_inactive", None
    source = await scoped(db, row["source"], org_id, row["source_id"])
    if not source:
        return None, None, "source_missing", None
    data, reason = await property_context(db, row, source)
    if reason:
        return data, None, reason, None
    scheduled = None
    if row["event"].startswith(("rent.reminder.", "rent.payment.confirmed")):
        policy = rent_notification_policy(org)
        if row["event"] == "rent.payment.confirmed":
            enabled = policy.payment_confirmation
        else:
            stage = "follow_up" if row["stage"] == "owner_follow_up" else row["stage"]
            enabled = getattr(policy, stage).enabled
        if not enabled:
            return data, None, "notification_type_disabled", None
        if row["stage"] == "owner_follow_up":
            today = now.astimezone(INDIA_TIME).date()
            for stage, rule, _ in policy.reminder_rules():
                automatic = scheduled_reminder_time(
                    {**row, "stage": stage, "context": {"due_date": source.get("due_date")}}, source, policy,
                )
                if rule.enabled and automatic and automatic.date() == today:
                    return data, None, "scheduled_reminder_today", None
        if row["event"].startswith("rent.reminder.") and "due_date" in row["context"]:
            scheduled = scheduled_reminder_time(row, source, policy)
            if not scheduled or now.astimezone(INDIA_TIME).date() > scheduled.date():
                return data, None, "stale_event", scheduled
            if source.get("pending_amount", 0) <= 0 or source.get("status") in ("paid", "waived"):
                return data, None, "stale_event", scheduled
            if now < scheduled:
                return data, None, scheduled, scheduled
            if payment_under_review(source):
                return data, None, now + timedelta(minutes=5), scheduled
    content = await business_data(db, row, source, now)
    if not content:
        return data, None, "stale_event", scheduled
    phone = await recipient_phone(db, row, source, org)
    if not phone:
        return data, None, "recipient_ineligible", scheduled
    return {**data, **content, "organization_name": org["name"]}, phone, None, scheduled


async def process_delivery(db, config, client, now):
    if not config.WHATSAPP_DELIVERY_ENABLED:
        return False

    lease_token = uuid4().hex
    row = await db.whatsapp_outbox.find_one_and_update(
        {"state": {"$in": ["queued", "retry", "sending"]}, "available_at": {"$lte": now}},
        {"$set": {"state": "sending", "lease_token": lease_token, "available_at": now + LEASE}},
        sort=[("available_at", 1)], return_document=ReturnDocument.AFTER,
    )
    if not row:
        return False

    key = {"_id": row["_id"], "organization_id": row["organization_id"], "lease_token": lease_token}
    patch = {}
    scheduled_rent = row["event"].startswith("rent.reminder.") and "due_date" in row["context"]
    if not scheduled_rent and now - utc(row["when"]) > MAX_AGE:
        patch.update(state="suppressed", reason="expired")
    elif row["attempts"] >= MAX_ATTEMPTS:
        patch.update(state="failed", reason="retry_limit")
    else:
        data, phone, reason, scheduled = await delivery_context(db, row, now)
        if data:
            patch.update(property_id=data["property_id"], unit_id=data["unit_id"])
        if isinstance(reason, datetime):
            patch.update(state="retry" if row["attempts"] else "queued", available_at=reason, reason="reminder_deferred")
        elif reason:
            patch.update(state="suppressed", reason=reason)
        else:
            mapping = await db.whatsapp_integrations.find_one({"_id": row["organization_id"], "verified": True})
            secret = resolve_credential(mapping)
            mapped_event = ((mapping or {}).get("events") or {}).get(row["event"])
            if not secret or not mapped_event or not mapping.get("external_tenant_id"):
                patch.update(state="suppressed", reason="integration_unverified")
            elif not mapping.get("verified_at") or utc(scheduled or row["when"]) < utc(mapping["verified_at"]):
                patch.update(state="suppressed", reason="before_integration_verification")
            else:
                envelope = client.envelope(mapping, row, phone, data)
                fingerprint = sha256(json.dumps(envelope, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
                if row.get("payload_hash") not in (None, fingerprint):
                    patch.update(state="suppressed", reason="retry_payload_changed")
                else:
                    claimed = await db.whatsapp_outbox.update_one(key, {
                        "$set": {"payload_hash": fingerprint, "last_attempt_at": now},
                        "$inc": {"attempts": 1},
                    })
                    if not claimed.matched_count:
                        return True
                    patch.update(await submit(client, secret, row, envelope, now))
    await db.whatsapp_outbox.update_one(key, {"$set": patch, "$unset": {"lease_token": ""}})
    return True


async def submit(client, secret, row, envelope, now):
    try:
        result = await client.submit(secret, row["idempotency_key"], envelope)
    except httpx.TransportError:
        retryable, retry_after = True, None
    except PlatformError as error:
        retryable, retry_after = error.retryable, error.retry_after
    else:
        return {
            "state": "accepted", "reason": None, "accepted_at": now,
            "request_id": result.request_id, "message_id": result.message_id,
            "delivery_status": result.delivery_status, "request_status": result.request_status,
            "external_tenant_id": envelope["external_tenant_id"],
            "tracking_at": now + timedelta(minutes=1),
        }
    if retryable and row["attempts"] + 1 < MAX_ATTEMPTS:
        delay = min(3600, max(30 * 2 ** row["attempts"], retry_after or 0))
        return {"state": "retry", "available_at": now + timedelta(seconds=delay), "reason": "temporary_platform_failure"}
    return {"state": "failed", "reason": "platform_failure"}


async def track_delivery(db, config, client, now):
    if not config.WHATSAPP_DELIVERY_ENABLED:
        return
    row = await db.whatsapp_outbox.find_one_and_update({
        "state": "accepted", "tracking_at": {"$lte": now},
        "delivery_status": {"$nin": list(TERMINAL_DELIVERY)},
        "request_status": {"$nin": ["failed", "cancelled"]},
        "accepted_at": {"$gte": now - timedelta(days=7)},
        "$or": [{"message_id": {"$type": "string"}}, {"request_id": {"$type": "string"}}],
    }, {"$set": {"tracking_at": now + timedelta(minutes=5)}}, sort=[("tracking_at", 1)])
    if not row:
        return
    mapping = await db.whatsapp_integrations.find_one({
        "_id": row["organization_id"], "external_tenant_id": row["external_tenant_id"], "verified": True,
    })
    secret = resolve_credential(mapping)
    if not secret:
        return
    try:
        result = await client.tracking(mapping, secret, row)
    except (PlatformError, httpx.TransportError):
        return
    await db.whatsapp_outbox.update_one({"_id": row["_id"], "organization_id": row["organization_id"]}, {"$set": {
        "request_id": result.request_id or row.get("request_id"),
        "message_id": result.message_id or row.get("message_id"),
        "delivery_status": result.delivery_status or row.get("delivery_status"),
        "request_status": result.request_status or row.get("request_status"),
        "tracked_at": now,
    }})


async def run_whatsapp(db, config):
    async with platform_http() as http:
        client = WhatsAppClient(http)
        schedule_at = bookings_at = utcnow()
        while True:
            try:
                now = utcnow()
                await recover_rent_payments(db)
                await drain_intents(db)
                if now >= schedule_at:
                    await schedule_daily(db, now, config)
                    schedule_at = now.replace(second=0, microsecond=0) + timedelta(minutes=1)
                if now >= bookings_at:
                    await schedule_ready_bookings(db, now)
                    bookings_at = now + timedelta(minutes=5)
                for _ in range(25):
                    if not await process_delivery(db, config, client, utcnow()):
                        break
                await track_delivery(db, config, client, now)
            except Exception:
                # Avoid including provider bodies, URLs or secrets in logs.
                logger.error("WhatsApp worker iteration failed", exc_info=False)
            await asyncio.sleep(10)
