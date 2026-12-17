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
from app.services.whatsapp_credentials import (
    INTEGRATION_STATUS_LABELS,
    migrate_legacy_whatsapp_integrations,
    open_payload,
    resolve_credential,
    seal_payload,
    sync_due_integrations,
    sync_organization_events,
)
from app.services.whatsapp_contracts import prepare_canonical_payload
from app.services.unit_occupancy import INDIA_TIME
from app.services.whatsapp_events import (
    drain_intents,
    is_property_whatsapp_enabled,
    payment_under_review,
    rent_notification_policy,
    schedule_daily,
    schedule_ready_bookings,
    scheduled_reminder_time,
    utc,
)
from app.services.whatsapp_payloads import build_canonical_business_data, business_data, scoped
from app.utils.helpers import utcnow

logger = logging.getLogger(__name__)
LEASE = timedelta(minutes=2)
MAX_AGE = timedelta(days=1)
MAX_ATTEMPTS = 6
TERMINAL_DELIVERY = ("delivered", "read", "failed")

REASON_DESCRIPTIONS = {
    "organization_disabled": "Organization WhatsApp Alerts are disabled.",
    "before_organization_activation": "Notification occurred before Organization WhatsApp Alerts were enabled.",
    "organization_inactive": "Organization is inactive or suspended.",
    "source_missing": "Underlying business record no longer exists.",
    "property_disabled": "WhatsApp Alerts are disabled for this property.",
    "source_property_disabled": "Origin property WhatsApp Alerts are disabled.",
    "assignment_changed": "Resident unit assignment changed before delivery.",
    "source_scope_changed": "Source record property or unit changed before delivery.",
    "unit_missing": "Linked unit was not found.",
    "unit_scope_mismatch": "Unit does not belong to the expected property.",
    "notification_type_disabled": "Matching notification rule or event type is disabled.",
    "property_type_mismatch": "Rule does not apply to this property's property type.",
    "scheduled_reminder_today": "Same-day automatic reminder already scheduled.",
    "stale_event": "Notification is no longer applicable (e.g., invoice already settled or past schedule date).",
    "recipient_ineligible": "Recipient phone is missing/invalid or lacks active WhatsApp opt-in consent.",
    "integration_unverified": "Organization WhatsApp event is not authorized, incompatible, or credentials are missing.",
    "before_integration_verification": "Notification occurred before the rule/integration was verified.",
    "event_schema_invalid": "Generated payload failed centralized event schema validation.",
    "expired": "Immediate notification exceeded maximum delivery age window.",
    "retry_limit": "Maximum delivery retry attempts reached.",
    "retry_payload_changed": "Payload changed across retry; manual reconciliation required.",
    "replay_credential_changed": "Encrypted outbox payload could not be opened with current credentials.",
    "business_data_invalid": "Required business data fields were invalid or incomplete.",
    "temporary_platform_failure": "Centralized WhatsApp platform returned a temporary error; queued for retry.",
    "platform_failure": "Centralized WhatsApp platform rejected the submission.",
}


def delivery_reason_detail(reason: str | None, *, detail: str | None = None, invalid_fields=None, http_status=None) -> str | None:
    if detail:
        return detail
    if not reason:
        return None
    base = REASON_DESCRIPTIONS.get(reason, reason.replace("_", " ").capitalize() + ".")
    if reason == "event_schema_invalid" and invalid_fields:
        return f"{base} Invalid field(s): {', '.join(invalid_fields)}"
    if reason in ("platform_failure", "temporary_platform_failure") and http_status is not None:
        return f"{base} (HTTP {http_status})"
    return base


async def diagnose_recipient_phone(db, row, source, org):
    role, recipient, org_id = row["role"], row["recipient_id"], row["organization_id"]
    if role == "applicant":
        if row["source"] != "room_bookings" or recipient != row["source_id"]:
            return None, "Recipient applicant ID does not match booking record."
        record = source
    elif role == "owner":
        expected = source.get("owner_id") if row["source"] == "room_bookings" else org.get("owner_user_id")
        if recipient != expected or not ObjectId.is_valid(recipient):
            return None, "Recipient owner ID does not match property/organization owner."
        organizations = [org_id, None] if recipient == org.get("owner_user_id") else [org_id]
        record = await db.users.find_one({
            "_id": ObjectId(recipient), "role": "owner", "is_active": {"$ne": False},
            "organization_id": {"$in": organizations},
        })
    else:
        source_resident = row["source_id"] if row["source"] == "tenants" else source.get("tenant_id")
        if row["source"] != "announcements" and source_resident != recipient:
            return None, "Recipient tenant ID does not match source record."
        record = await scoped(db, "tenants", org_id, recipient)
    if not record or record.get("is_active") is False:
        return None, f"{role.capitalize()} recipient ({recipient}) is inactive or missing."
    phone = normalize_phone(record.get("phone"))
    if not phone:
        return None, f"{role.capitalize()} recipient ({recipient}) has no valid phone number."
    consent = await db.whatsapp_recipients.find_one({
        "organization_id": org_id, "role": role, "recipient_id": recipient,
    }, {"enabled": 1, "phone": 1})
    if not consent:
        return None, f"{role.capitalize()} ({recipient}) has no WhatsApp opt-in consent record for their current phone."
    if consent.get("enabled") is not True:
        return None, f"{role.capitalize()} ({recipient}) WhatsApp opt-in consent is disabled."
    if consent.get("phone") != phone:
        return None, f"{role.capitalize()} ({recipient}) phone changed since last opt-in; re-consent required."
    return phone, None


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
    phone, _ = await diagnose_recipient_phone(db, row, source, org)
    return phone


async def property_context(db, row, source, org=None):
    org_id = row["organization_id"]
    if org is None and ObjectId.is_valid(org_id):
        org = await db.organizations.find_one({"_id": ObjectId(org_id)}, {"settings.feature_whatsapp": 1})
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
            if not is_property_whatsapp_enabled(org, origin):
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
    if not is_property_whatsapp_enabled(org, prop):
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
    org_settings = (org.get("settings") or {}) if org else {}
    if not org or org_settings.get("feature_whatsapp") is not True:
        return None, None, "organization_disabled", None
    enabled_at = org_settings.get("whatsapp_enabled_at")
    if enabled_at and utc(row["when"]) < utc(enabled_at):
        return None, None, "before_organization_activation", None
    if org.get("status") not in (None, "active"):
        return None, None, "organization_inactive", None
    source = await scoped(db, row["source"], org_id, row["source_id"])
    if not source:
        return None, None, "source_missing", None
    data, reason = await property_context(db, row, source, org=org)
    if reason:
        return data, None, reason, None
    integration = await db.whatsapp_integrations.find_one(
        {"_id": org_id}, {"enabled_events": 1},
    )
    enabled_events = (integration or {}).get("enabled_events")
    if isinstance(enabled_events, dict) and enabled_events.get(row["event"]) is not True:
        return data, None, "notification_type_disabled", None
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
    phone, recipient_detail = await diagnose_recipient_phone(db, row, source, org)
    if not phone:
        return {**data, "_recipient_detail": recipient_detail}, None, "recipient_ineligible", scheduled
    resolved = {**data, **content, "organization_name": org["name"]}
    resolved = {key: value for key, value in resolved.items() if value is not None or key == "planned_vacate_date"}
    return resolved, phone, None, scheduled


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
        try:
            data, phone, reason, scheduled = await delivery_context(db, row, now)
        except (KeyError, ValueError, TypeError):
            detail = delivery_reason_detail("business_data_invalid")
            logger.error(
                "WhatsApp outbox failed org=%s event=%s rule_id=%s outbox=%s reason=business_data_invalid detail=%s",
                row.get("organization_id"), row.get("event"), row.get("rule_id"), row.get("_id"), detail,
            )
            await db.whatsapp_outbox.update_one(key, {"$set": {
                "state": "reconciliation_required" if row["attempts"] else "failed",
                "reason": "business_data_invalid", "reason_detail": detail, "outcome_uncertain": bool(row["attempts"]),
            }, "$unset": {"lease_token": ""}})
            return True
        recipient_detail = (data or {}).pop("_recipient_detail", None)
        if data:
            patch.update(property_id=data.get("property_id"), unit_id=data.get("unit_id"))
        if isinstance(reason, datetime):
            patch.update(state="retry" if row["attempts"] else "queued", available_at=reason, reason="reminder_deferred")
        elif reason:
            patch.update(state="suppressed", reason=reason, reason_detail=delivery_reason_detail(reason, detail=recipient_detail))
        else:
            mapping = await db.whatsapp_integrations.find_one({"_id": row["organization_id"]})
            has_registry = isinstance((mapping or {}).get("event_registry"), list)
            interval = getattr(config, "WHATSAPP_SYNC_INTERVAL_SECONDS", 300)
            needs_registry_sync = (
                has_registry and (
                    mapping.get("sync_needed")
                    or (mapping.get("sync_expires_at") is not None and utc(mapping["sync_expires_at"]) <= utc(now))
                )
            ) or (
                not has_registry
                and not mapping.get("verified")
                and not mapping.get("events")
                and mapping.get("sync_needed")
            )
            if (
                mapping
                and needs_registry_sync
                and hasattr(client, "health")
                and hasattr(client, "events")
            ):
                await sync_organization_events(
                    db, row["organization_id"], client=client, force=True, now=now, sync_interval_seconds=interval,
                )
                mapping = await db.whatsapp_integrations.find_one({"_id": row["organization_id"]})
                has_registry = isinstance((mapping or {}).get("event_registry"), list)

            secret = resolve_credential(mapping)
            mapped_event = None
            contract = None
            verified_at = None
            registry_detail = None

            if not mapping or not secret or not mapping.get("external_tenant_id"):
                registry_detail = "Organization WhatsApp credentials or external tenant ID are not configured."
            elif mapping.get("integration_status") == "authentication_failed":
                registry_detail = mapping.get("status_reason") or "Central WhatsApp authentication failed."
            elif has_registry:
                expires_at = mapping.get("sync_expires_at")
                max_stale = timedelta(seconds=max(interval * 3, 900))
                if expires_at is None or (utc(now) - utc(expires_at)) > max_stale:
                    registry_detail = "Synchronized WhatsApp event registry has expired and could not be refreshed."
                else:
                    entry = next(
                        (
                            item for item in mapping.get("event_registry") or []
                            if item.get("canonical_event") == row["event"]
                        ),
                        None,
                    )
                    if entry and entry.get("compatible") is True and entry.get("available") is True:
                        mapped_event = entry.get("discovered_event")
                        contract = entry.get("input_schema")
                        verified_at = entry.get("verified_at") or mapping.get("verified_at")
                    elif entry:
                        errs = entry.get("compatibility_errors") or []
                        registry_detail = errs[0] if errs else f"Event '{row['event']}' is incompatible or unavailable centrally."
                    elif (
                        mapping.get("migration_status") == "manual_review_required"
                        and mapping.get("verified") is True
                        and (mapping.get("events") or {}).get(row["event"])
                    ):
                        mapped_event = mapping["events"][row["event"]]
                        contract = (mapping.get("contracts") or {}).get(row["event"])
                        verified_at = mapping.get("verified_at")
                    else:
                        registry_detail = f"Event '{row['event']}' is not enabled on the central platform for this organization."
            elif mapping.get("verified") is True:
                mapped_event = (mapping.get("events") or {}).get(row["event"])
                contract = (mapping.get("contracts") or {}).get(row["event"])
                verified_at = mapping.get("verified_at")
                if not mapped_event:
                    registry_detail = f"Event '{row['event']}' is not configured for this organization."
            else:
                registry_detail = "Organization WhatsApp integration is not ready yet."

            if not secret or not mapped_event or not (mapping or {}).get("external_tenant_id"):
                patch.update(state="suppressed", reason="integration_unverified", reason_detail=registry_detail)
            elif not verified_at or utc(scheduled or row["when"]) < utc(verified_at):
                patch.update(state="suppressed", reason="before_integration_verification")
            else:
                try:
                    org_doc = (
                        await db.organizations.find_one({"_id": ObjectId(row["organization_id"])})
                        if ObjectId.is_valid(row["organization_id"]) else None
                    )
                    canonical_data = await build_canonical_business_data(db, row, org_doc, data)
                    outbound_data, invalid = prepare_canonical_payload(
                        row["event"],
                        canonical_data,
                        contract,
                        recipient_role=row.get("role"),
                    )
                except (ValueError, TypeError):
                    outbound_data = data
                    invalid = ["$schema"]
                patch["central_event"] = mapped_event
                envelope = client.envelope(
                    {**mapping, "events": {**(mapping.get("events") or {}), row["event"]: mapped_event}},
                    row,
                    phone,
                    outbound_data,
                )
                if invalid:
                    detail = delivery_reason_detail("event_schema_invalid", invalid_fields=invalid)
                    patch.update(state="failed", reason="event_schema_invalid", reason_detail=detail, invalid_fields=invalid)
                    if row["attempts"]:
                        patch.update(state="reconciliation_required", outcome_uncertain=True)
                    logger.error(
                        "WhatsApp outbox %s org=%s event=%s outbox=%s reason=event_schema_invalid detail=%s",
                        patch["state"], row.get("organization_id"), row.get("event"), row.get("_id"), detail,
                    )
                    await db.whatsapp_outbox.update_one(key, {"$set": patch, "$unset": {"lease_token": ""}})
                    return True
                fingerprint = sha256(json.dumps(envelope, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
                if row.get("payload_hash") not in (None, fingerprint):
                    patch.update(
                        state="reconciliation_required",
                        reason="retry_payload_changed",
                        reason_detail=delivery_reason_detail("retry_payload_changed"),
                        outcome_uncertain=True,
                    )
                else:
                    # Preserve identical JSON key ordering on first send and replay.
                    envelope = json.loads(json.dumps(envelope, sort_keys=True, allow_nan=False))
                    if row.get("payload_ciphertext"):
                        try:
                            envelope = open_payload(row["payload_ciphertext"], secret, row["_id"])
                        except Exception:
                            detail = delivery_reason_detail("replay_credential_changed")
                            logger.error(
                                "WhatsApp outbox reconciliation_required org=%s event=%s outbox=%s reason=replay_credential_changed",
                                row.get("organization_id"), row.get("event"), row.get("_id"),
                            )
                            await db.whatsapp_outbox.update_one(key, {"$set": {
                                "state": "reconciliation_required", "reason": "replay_credential_changed",
                                "reason_detail": detail, "outcome_uncertain": True,
                            }, "$unset": {"lease_token": ""}})
                            return True
                    claimed = await db.whatsapp_outbox.update_one(key, {
                        "$set": {
                            "payload_hash": fingerprint, "last_attempt_at": now,
                            "payload_ciphertext": row.get("payload_ciphertext") or seal_payload(envelope, secret, row["_id"]),
                            "recipient_hash": sha256(phone.encode()).hexdigest(),
                            "outcome_uncertain": True,
                        },
                        "$inc": {"attempts": 1},
                    })
                    if not claimed.matched_count:
                        return True
                    patch.update(await submit(client, secret, row, envelope, now))
                    if patch.get("http_status") in (401, 403, 404, 422):
                        sync_patch = {"sync_needed": True}
                        if patch["http_status"] in (401, 403):
                            sync_patch.update({
                                "integration_status": "authentication_failed",
                                "status_label": INTEGRATION_STATUS_LABELS["authentication_failed"],
                                "connection_status": "authentication_failed",
                            })
                        await db.whatsapp_integrations.update_one(
                            {"_id": row["organization_id"]},
                            {"$set": sync_patch},
                        )
    if patch.get("reason") and "reason_detail" not in patch:
        patch["reason_detail"] = delivery_reason_detail(patch["reason"], http_status=patch.get("http_status"))
    if patch.get("state") == "accepted":
        patch["reason_detail"] = None
        logger.info(
            "WhatsApp outbox accepted org=%s event=%s central_event=%s rule_id=%s outbox=%s request_id=%s",
            row.get("organization_id"), row.get("event"), row.get("central_event"),
            row.get("rule_id"), row.get("_id"), patch.get("request_id"),
        )
    elif patch.get("state") == "suppressed":
        logger.warning(
            "WhatsApp outbox suppressed org=%s event=%s rule_id=%s outbox=%s role=%s recipient=%s reason=%s detail=%s",
            row.get("organization_id"), row.get("event"), row.get("rule_id"),
            row.get("_id"), row.get("role"), row.get("recipient_id"),
            patch.get("reason"), patch.get("reason_detail"),
        )
    elif patch.get("state") in ("failed", "reconciliation_required", "retry"):
        logger.error(
            "WhatsApp outbox %s org=%s event=%s rule_id=%s outbox=%s reason=%s detail=%s http=%s",
            patch.get("state"), row.get("organization_id"), row.get("event"), row.get("rule_id"),
            row.get("_id"), patch.get("reason"), patch.get("reason_detail"), patch.get("http_status"),
        )
    if row["attempts"] and patch.get("state") in ("suppressed", "failed") and row.get("outcome_uncertain", True):
        patch.update(reconciliation_required=True, outcome_uncertain=True)
    await db.whatsapp_outbox.update_one(key, {"$set": patch, "$unset": {"lease_token": ""}})
    return True


async def submit(client, secret, row, envelope, now):
    try:
        result = await client.submit(secret, row["idempotency_key"], envelope)
    except httpx.TransportError:
        retryable, retry_after, status_code = True, None, None
    except PlatformError as error:
        retryable, retry_after, status_code = error.retryable, error.retry_after, error.status_code
    else:
        return {
            "state": "accepted", "reason": None, "accepted_at": now,
            "outcome_uncertain": False, **result.metadata(),
            "request_id": result.request_id, "message_id": result.message_id,
            "delivery_status": result.delivery_status, "request_status": result.request_status,
            "external_tenant_id": envelope["external_tenant_id"],
            "tracking_at": now + timedelta(minutes=1),
        }
    if retryable and row["attempts"] + 1 < MAX_ATTEMPTS:
        delay = max(min(3600, 30 * 2 ** row["attempts"]), retry_after or 0)
        return {"state": "retry", "available_at": now + timedelta(seconds=delay),
                "reason": "temporary_platform_failure", "http_status": status_code,
                "outcome_uncertain": row.get("outcome_uncertain", False) or status_code is None or status_code >= 500}
    uncertain = row.get("outcome_uncertain", False) or status_code is None or status_code >= 500 or status_code == 409
    return {"state": "reconciliation_required" if uncertain else "failed", "reason": "platform_failure",
            "http_status": status_code, "outcome_uncertain": uncertain}


async def track_delivery(db, config, client, now):
    if not config.WHATSAPP_DELIVERY_ENABLED:
        return
    await db.whatsapp_outbox.update_many({
        "state": "accepted", "accepted_at": {"$lt": now - timedelta(days=7)},
        "delivery_status": {"$nin": list(TERMINAL_DELIVERY)},
        "request_status": {"$nin": ["failed", "cancelled"]},
        "execution_status": {"$nin": ["failed", "cancelled"]},
    }, {"$set": {"tracking_status": "expired_unknown"}})
    row = await db.whatsapp_outbox.find_one_and_update({
        "state": "accepted", "tracking_at": {"$lte": now},
        "delivery_status": {"$nin": list(TERMINAL_DELIVERY)},
        "request_status": {"$nin": ["failed", "cancelled"]},
        "execution_status": {"$nin": ["failed", "cancelled"]},
        "accepted_at": {"$gte": now - timedelta(days=7)},
        "$or": [{"message_id": {"$type": "string"}}, {"request_id": {"$type": "string"}}],
    }, {"$set": {"tracking_at": now + timedelta(minutes=5)}}, sort=[("tracking_at", 1)])
    if not row:
        return
    mapping = await db.whatsapp_integrations.find_one({
        "_id": row["organization_id"], "external_tenant_id": row["external_tenant_id"],
    })
    secret = resolve_credential(mapping)
    if not secret:
        await db.whatsapp_outbox.update_one({"_id": row["_id"]}, {"$set": {"tracking_status": "credential_unavailable"}})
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
        "tracking_status": "tracked", **result.metadata(),
    }})


async def run_whatsapp(db, config):
    async with platform_http() as http:
        client = WhatsAppClient(http)
        try:
            await migrate_legacy_whatsapp_integrations(db)
        except Exception:
            logger.error("WhatsApp legacy migration check failed", exc_info=False)
        schedule_at = bookings_at = sync_at = utcnow()
        while True:
            try:
                now = utcnow()
                await recover_rent_payments(db)
                await drain_intents(db)
                if now >= sync_at:
                    await sync_due_integrations(db, config, client, now)
                    sync_at = now + timedelta(seconds=30)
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
