"""Persist WhatsApp event intents alongside the business state that produced them."""
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
import json
from uuid import uuid4

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.schemas.organization import WhatsAppRentNotifications
from app.services.unit_occupancy import INDIA_TIME
from app.utils.helpers import utcnow

PENDING = "whatsapp_pending"
SOURCES = (
    "rent_invoices", "room_bookings", "tenant_assignments", "tenants",
    "maintenance_requests", "rental_agreements", "announcements",
)
REMINDER_STATUSES = ("pending", "overdue", "partially_paid")
# Common required fields, plus the conditional fields the same workflow can receive.
SCOPE_FIELDS = frozenset({"organization_id", "property_id", "unit_id", "organization_name"})
DISPLAY_FIELDS = frozenset({"property_name", "unit_label"})
INVOICE_FIELDS = frozenset({"invoice_id", "invoice_number", "billing_month", "due_date", "pending_amount"})
EVENT_FIELDS = {
    **{f"rent.reminder.{stage}": (INVOICE_FIELDS, set()) for stage in ("upcoming", "due_today", "overdue", "follow_up")},
    "rent.invoice.updated": (INVOICE_FIELDS | {"change"}, set()),
    "rent.payment.confirmed": ({"invoice_id", "payment_id", "billing_month", "amount", "receipt_number", "pending_amount"}, set()),
    "rent.payment.review_required": (INVOICE_FIELDS | {"resident_name", "amount", "reported_at"}, set()),
    "rent.payment.not_verified": (INVOICE_FIELDS | {"reason", "reported_at", "rejected_at"}, set()),
    "booking.action_required": ({"booking_id", "status", "applicant_name", "move_in_date", "hold_until"}, {"onboarded_tenant_id"}),
    "booking.status_changed": ({"booking_id", "status", "move_in_date", "hold_until"}, {"onboarded_tenant_id"}),
    "occupancy.updated": ({"assignment_id", "change"}, {
        "joining_date", "booking_id", "transfer_id", "effective_date", "source_property_id", "source_unit_id",
        "planned_vacate_date", "vacated_date",
    }),
    "portal.access_ready": ({"tenant_id", "login_id"}, {"assignment_id", "joining_date"}),
    "maintenance.review_required": ({"request_id", "request_number", "priority", "category", "status"}, set()),
    "maintenance.status_changed": ({"request_id", "request_number", "priority", "category", "status"}, set()),
    "agreement.updated": ({"agreement_id", "agreement_number", "start_date", "end_date", "status", "change"}, set()),
    "announcement.published": ({"announcement_id", "title", "message", "target"}, set()),
}


def incompatible_mapping(event, schema):
    from app.services.whatsapp_contracts import checked_schema
    try:
        checked_schema(schema)
    except (ValueError, TypeError, RecursionError):
        return {"$schema"}
    required, conditional = EVENT_FIELDS[event]
    guaranteed = required | SCOPE_FIELDS
    if event not in ("portal.access_ready", "announcement.published"):
        guaranteed |= DISPLAY_FIELDS
    else:
        guaranteed -= {"unit_id", "property_id"}
    expected = required | conditional | SCOPE_FIELDS | DISPLAY_FIELDS
    properties = schema.get("properties") or {}
    invalid = set(schema.get("required") or []) - guaranteed
    if schema.get("additionalProperties") is False:
        invalid |= expected - properties.keys()
    for field in expected & properties.keys():
        rules = properties[field]
        if isinstance(rules, dict) and rules.get("type"):
            expected_type = "number" if field in ("amount", "pending_amount") else "string"
            allowed = rules["type"] if isinstance(rules["type"], list) else [rules["type"]]
            if expected_type not in allowed or (field == "planned_vacate_date" and "null" not in allowed):
                invalid.add(field)
    return invalid


def intent(event, stage, *, version=None, role="tenant", recipient_id=None, when=None, **context):
    return {
        "event": event, "stage": stage, "version": version or uuid4().hex,
        "role": role, "recipient_id": recipient_id, "when": when or utcnow(),
        "context": context,
    }


def append_intents(*items):
    """Include in the same MongoDB update that persists a business transition."""
    return {"$push": {PENDING: {"$each": list(items)}}} if items else {}


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def payment_under_review(invoice):
    claim = invoice.get("claimed_payment") or {}
    return invoice.get("status") == "under_review" or bool(invoice.get("payment_claimed")) or (
        claim.get("status") == "pending_verification" and invoice.get("payment_claimed") is not False
    )


def reminder_eligible(invoice):
    return (
        invoice.get("status") in REMINDER_STATUSES
        and not payment_under_review(invoice)
        and invoice.get("pending_amount", 0) > 0
    )


def rent_notification_policy(org):
    return WhatsAppRentNotifications.model_validate((org.get("settings") or {}).get("whatsapp_rent_notifications", {}))


def reminder_time(day, rule, policy):
    return datetime.combine(day, time.fromisoformat(rule.delivery_time or policy.delivery_time), INDIA_TIME)


def property_whatsapp_state(org: dict | None, prop: dict | None) -> dict:
    """Resolve effective property WhatsApp enablement with organization inheritance and opt-out preservation.

    Rules:
    - Organization OFF -> all properties blocked (effective_enabled=False).
    - Organization ON -> properties with whatsapp_preference='inherit' (or new/unconfigured records) inherit ON.
    - Explicit opt-out (whatsapp_preference='disabled') stays disabled even when org is ON.
    - Legacy records with whatsapp_enabled=False and no whatsapp_preference are preserved as disabled
      (legacy_ambiguous=True) rather than silently overriding potential intentional opt-outs.
    """
    org_enabled = bool(org and (org.get("settings") or {}).get("feature_whatsapp") is True)
    if not prop:
        return {
            "effective_enabled": False,
            "preference": "disabled",
            "org_enabled": org_enabled,
            "can_enable": org_enabled,
            "legacy_ambiguous": False,
        }
    pref = prop.get("whatsapp_preference")
    raw_enabled = prop.get("whatsapp_enabled")
    if pref == "disabled":
        return {
            "effective_enabled": False,
            "preference": "disabled",
            "org_enabled": org_enabled,
            "can_enable": org_enabled,
            "legacy_ambiguous": False,
        }
    if pref == "inherit":
        return {
            "effective_enabled": org_enabled,
            "preference": "inherit",
            "org_enabled": org_enabled,
            "can_enable": org_enabled,
            "legacy_ambiguous": False,
        }
    if raw_enabled is False:
        return {
            "effective_enabled": False,
            "preference": "disabled",
            "org_enabled": org_enabled,
            "can_enable": org_enabled,
            "legacy_ambiguous": True,
        }
    return {
        "effective_enabled": org_enabled,
        "preference": "inherit",
        "org_enabled": org_enabled,
        "can_enable": org_enabled,
        "legacy_ambiguous": False,
    }


def is_property_whatsapp_enabled(org: dict | None, prop: dict | None) -> bool:
    return property_whatsapp_state(org, prop)["effective_enabled"]


def scheduled_reminder_time(row, invoice, policy):
    due_date = invoice.get("due_date")
    if row["context"].get("due_date") != due_date:
        return None
    try:
        due = date.fromisoformat(due_date)
    except (TypeError, ValueError):
        return None
    for stage, rule, offset in policy.reminder_rules():
        if stage == row["stage"] and rule.enabled:
            return reminder_time(due + timedelta(days=offset), rule, policy)
    return None


async def enqueue(db, collection, source, item):
    org_id = source.get("organization_id")
    if not org_id or not item.get("recipient_id"):
        return
    identity = [org_id, collection, str(source["_id"]), item["event"], item["stage"],
                item["version"], item["role"], str(item["recipient_id"])]
    key = sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()
    context = item["context"]
    row = {
        **item, "_id": key, "idempotency_key": key, "organization_id": org_id,
        "source": collection, "source_id": str(source["_id"]),
        "property_id": context.get("property_id", source.get("property_id")),
        "unit_id": context.get("unit_id", source.get("unit_id")),
        "source_property_id": context.get("source_property_id"),
        "state": "queued", "attempts": 0, "available_at": item["when"], "created_at": utcnow(),
    }
    try:
        inserted = await db.whatsapp_outbox.update_one({"_id": key}, {"$setOnInsert": row}, upsert=True)
        if inserted.upserted_id is None and item["event"].startswith("rent.reminder.") and "due_date" in context:
            await db.whatsapp_outbox.update_one(
                {"_id": key, "state": "queued", "attempts": 0, "when": {"$ne": item["when"]}},
                {"$set": {"when": item["when"], "available_at": item["when"]}},
            )
    except DuplicateKeyError:
        # Another worker materialized the same logical notification.
        if not await db.whatsapp_outbox.find_one({"_id": key}, {"_id": 1}):
            raise


async def announcement_recipients(db, source):
    scope = {"organization_id": source["organization_id"]}
    if source["target"] == "building":
        async for assignment in db.tenant_assignments.find({
            **scope, "property_id": source.get("property_id"), "is_active": True,
        }):
            yield assignment["tenant_id"], assignment["property_id"], assignment["unit_id"]
        return
    if source["target"] not in ("all", "tenant"):
        return
    query = scope.copy()
    if source["target"] == "tenant":
        if not ObjectId.is_valid(source.get("tenant_id")):
            return
        query["_id"] = ObjectId(source["tenant_id"])
    async for resident in db.tenants.find(query, {"_id": 1}):
        resident_id = str(resident["_id"])
        assignment = await db.tenant_assignments.find_one(
            {**scope, "tenant_id": resident_id, "is_active": True}, sort=[("_id", -1)],
        ) or {}
        yield resident_id, assignment.get("property_id"), assignment.get("unit_id")


async def drain_intents(db):
    for collection in SOURCES:
        async for source in db[collection].find({f"{PENDING}.0": {"$exists": True}}).limit(100):
            for item in source[PENDING]:
                if item["event"] == "announcement.published":
                    async for resident, property_id, unit_id in announcement_recipients(db, source):
                        await enqueue(db, collection, source, {
                            **item, "recipient_id": resident,
                            "context": {"property_id": property_id, "unit_id": unit_id},
                        })
                else:
                    queued = item
                    if collection == "maintenance_requests" and ObjectId.is_valid(source.get("unit_id")):
                        unit = await db.units.find_one({
                            "_id": ObjectId(source["unit_id"]), "organization_id": source["organization_id"],
                        }, {"property_id": 1})
                        if unit:
                            queued = {**item, "context": {**item["context"], "property_id": unit["property_id"]}}
                    await enqueue(db, collection, source, queued)
                await db[collection].update_one(
                    {"_id": source["_id"], "organization_id": source["organization_id"]},
                    {"$pull": {PENDING: item}},
                )


async def schedule_daily(db, now, config):
    today = now.astimezone(INDIA_TIME).date()
    agreement_time = datetime.combine(today, time(config.WHATSAPP_SEND_HOUR), INDIA_TIME)
    async for org in db.organizations.find(
        {"settings.feature_whatsapp": True, "status": {"$in": [None, "active"]}},
        {"owner_user_id": 1, "settings.whatsapp_rent_notifications": 1},
    ):
        scope = {"organization_id": str(org["_id"])}
        integration = await db.whatsapp_integrations.find_one(
            {"_id": scope["organization_id"]}, {"enabled_events": 1},
        )
        enabled_events = (integration or {}).get("enabled_events")
        policy = rent_notification_policy(org)

        for stage, rule, offset in policy.reminder_rules():
            event_name = f"rent.reminder.{stage}"
            if isinstance(enabled_events, dict) and enabled_events.get(event_name) is not True:
                continue
            send_time = reminder_time(today, rule, policy)
            if not rule.enabled or now < send_time:
                continue
            value = (today - timedelta(days=offset)).isoformat()
            async for invoice in db.rent_invoices.find({
                **scope, "due_date": value, "status": {"$in": list(REMINDER_STATUSES)},
                "pending_amount": {"$gt": 0}, "payment_claimed": {"$ne": True},
            }):
                if reminder_eligible(invoice):
                    await enqueue(db, "rent_invoices", invoice, intent(
                        event_name, stage, version=value, when=send_time,
                        due_date=value, recipient_id=invoice.get("tenant_id"),
                    ))
        if now < agreement_time:
            continue
        if isinstance(enabled_events, dict) and enabled_events.get("agreement.updated") is not True:
            continue
        end_date = (today + timedelta(days=30)).isoformat()
        async for agreement in db.rental_agreements.find({
            **scope, "end_date": end_date, "status": {"$in": ["active", "expiring"]},
        }):
            for role, recipient in (("tenant", agreement.get("tenant_id")), ("owner", org.get("owner_user_id"))):
                await enqueue(db, "rental_agreements", agreement, intent(
                    "agreement.updated", "ending_soon", version=end_date, when=agreement_time,
                    role=role, recipient_id=recipient, end_date=end_date,
                ))


async def schedule_ready_bookings(db, now):
    async for booking in db.room_bookings.find({
        "status": "confirmed", "hold_until": {"$gt": now},
        "whatsapp_assignment_deferred": True,
    }):
        from app.services.whatsapp_payloads import booking_ready
        if await booking_ready(db, booking, now):
            await enqueue(db, "room_bookings", booking, intent(
                "booking.action_required", "ready_to_assign", version="ready",
                role="owner", recipient_id=booking.get("owner_id"),
            ))
