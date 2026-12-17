"""Administrative configuration, automatic event discovery, and scoped outbound delivery history."""
from typing import Annotated, Literal

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query
import httpx
from pydantic import BaseModel, Field, StrictBool
from pymongo.errors import DuplicateKeyError

from app.api.dependencies.auth import require_owner, require_super_admin
from app.config.settings import settings
from app.database.connection import get_db
from app.schemas.organization import WhatsAppRentNotifications
from app.services.whatsapp_client import PlatformError, WhatsAppClient, platform_http
from app.services.whatsapp_contracts import (
    analyze_discovered_events,
    catalog,
    supported_property_types_meta,
)
from app.services.whatsapp_credentials import (
    credential_configured,
    integration_readiness_summary,
    resolve_credential,
    sync_organization_events,
)
from app.services.whatsapp_delivery import normalize_phone
from app.services.whatsapp_events import EVENT_FIELDS
from app.utils.helpers import serialize_doc, utcnow

router = APIRouter(tags=["WhatsApp integration"])
ADMIN_PATH = "/super-admin/organizations/{org_id}/whatsapp"
EventName = Annotated[str, Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_.-]{0,99}$")]


class IntegrationSettings(BaseModel):
    external_tenant_id: str | None = Field(default=None, min_length=1, max_length=100)
    credential_ref: str | None = Field(default=None, pattern=r"^WHATSAPP_CREDENTIAL_[A-Z0-9_]+$", max_length=128)
    events: dict[str, EventName] | None = None
    enabled_events: dict[str, StrictBool] | None = None
    rent_notifications: WhatsAppRentNotifications | None = None


async def _organization_property_types(db, org_id: str) -> list[str]:
    values = await db.properties.distinct("property_type", {"organization_id": org_id})
    return sorted({v for v in values if isinstance(v, str) and v.strip()})


async def require_organization(db, org_id):
    if not ObjectId.is_valid(org_id):
        raise HTTPException(404, "Organization not found")
    org = await db.organizations.find_one(
        {"_id": ObjectId(org_id)},
        {"name": 1, "organization_code": 1, "status": 1, "settings": 1},
    )
    if not org:
        raise HTTPException(404, "Organization not found")
    return org


@router.get(ADMIN_PATH)
async def read_integration(org_id: str, admin=Depends(require_super_admin), db=Depends(get_db)):
    org = await require_organization(db, org_id)
    canonical_org_id = str(ObjectId(org_id))
    raw = await db.whatsapp_integrations.find_one(
        {"_id": canonical_org_id},
        {
            "_id": 0,
            "external_tenant_id": 1,
            "events": 1,
            "enabled_events": 1,
            "event_registry": 1,
            "integration_status": 1,
            "status_label": 1,
            "status_reason": 1,
            "connection_status": 1,
            "discovered_count": 1,
            "compatible_count": 1,
            "incompatible_count": 1,
            "unsupported_count": 1,
            "last_synced_at": 1,
            "sync_expires_at": 1,
            "sync_error": 1,
            "verified": 1,
            "verified_at": 1,
            "contracts": 1,
            "encrypted_api_key": 1,
            "credential_ref": 1,
            "migration_status": 1,
            "migration_warnings": 1,
        },
    )
    readiness = integration_readiness_summary(org, raw, global_delivery_enabled=settings.WHATSAPP_DELIVERY_ENABLED)
    settings_doc = org.get("settings") or {}
    rent_notifications = WhatsAppRentNotifications.model_validate(
        settings_doc.get("whatsapp_rent_notifications", {})
    ).model_dump()
    mapping = None
    if raw:
        mapping = {
            "external_tenant_id": raw.get("external_tenant_id"),
            "integration_status": readiness["integration_status"],
            "status_label": readiness["status_label"],
            "status_reason": readiness["status_reason"],
            "connection_status": readiness["connection_status"],
            "discovered_count": readiness["discovered_count"],
            "compatible_count": readiness["compatible_count"],
            "incompatible_count": readiness["incompatible_count"],
            "unsupported_count": readiness["unsupported_count"],
            "last_synced_at": readiness["last_synced_at"],
            "sync_expires_at": readiness["sync_expires_at"],
            "sync_error": readiness["sync_error"],
            "event_registry": raw.get("event_registry") or [],
            "events": raw.get("events") or {},
            "enabled_events": raw.get("enabled_events"),
            "verified": readiness["verified"],
            "verified_at": readiness["verified_at"],
            "key_configured": readiness["key_configured"],
            "migration_status": raw.get("migration_status"),
            "migration_warnings": raw.get("migration_warnings") or [],
        }
    org_property_types = await _organization_property_types(db, canonical_org_id)
    return {
        "success": True,
        "data": serialize_doc(mapping),
        "readiness": serialize_doc(readiness),
        "organization": {
            "id": str(org["_id"]),
            "name": org.get("name"),
            "organization_code": org.get("organization_code"),
            "status": org.get("status"),
            "feature_whatsapp": settings_doc.get("feature_whatsapp") is True,
            "whatsapp_key_configured": readiness["key_configured"],
        },
        "organization_property_types": org_property_types,
        "supported_property_types": supported_property_types_meta(org_property_types),
        "global_delivery_enabled": settings.WHATSAPP_DELIVERY_ENABLED,
        "live_delivery_ready": readiness["live_delivery_ready"],
        "rent_notifications": rent_notifications,
        "local_events": catalog(property_types=org_property_types),
    }


def _sync_rent_policy(policy_dict: dict, enabled_events: dict[str, bool] | None) -> dict:
    synced = {**policy_dict}
    if not isinstance(enabled_events, dict):
        return policy_dict
    for stage in ("upcoming", "due_today", "overdue", "follow_up"):
        ev = f"rent.reminder.{stage}"
        if ev in enabled_events:
            synced[stage] = {**(synced.get(stage) or {}), "enabled": bool(enabled_events[ev])}
    if "rent.payment.confirmed" in enabled_events:
        synced["payment_confirmation"] = bool(enabled_events["rent.payment.confirmed"])
    return WhatsAppRentNotifications.model_validate(synced).model_dump()


@router.put(ADMIN_PATH)
async def configure_integration(
    org_id: str, data: IntegrationSettings, admin=Depends(require_super_admin), db=Depends(get_db),
):
    org = await require_organization(db, org_id)
    org_id = str(ObjectId(org_id))
    mapping = await db.whatsapp_integrations.find_one({"_id": org_id})

    if data.events is not None and (data.events.keys() - EVENT_FIELDS.keys()):
        raise HTTPException(422, "Unknown HousingApp WhatsApp event")
    if data.enabled_events is not None and (data.enabled_events.keys() - EVENT_FIELDS.keys()):
        raise HTTPException(422, "Unknown HousingApp WhatsApp event")

    changes: dict = {"updated_at": utcnow()}
    if data.events is not None:
        changes["events"] = data.events
    if data.enabled_events is not None:
        changes["enabled_events"] = {ev: bool(val) for ev, val in data.enabled_events.items()}

    if mapping and mapping.get("encrypted_api_key"):
        if data.external_tenant_id is not None or data.credential_ref is not None:
            raise HTTPException(422, "Manage the WhatsApp key in the organization editor")
    elif data.external_tenant_id is not None or data.credential_ref is not None or mapping is None:
        external_id = data.external_tenant_id or (mapping or {}).get("external_tenant_id")
        reference = data.credential_ref or (mapping or {}).get("credential_ref")
        if not external_id or not reference:
            raise HTTPException(422, "Configure the WhatsApp API key in the organization editor")
        changes.update(external_tenant_id=external_id, credential_ref=reference)
        if mapping is None:
            changes.setdefault("events", {})
            changes["verified"] = False

    try:
        if mapping:
            updated = await db.whatsapp_integrations.update_one(
                {"_id": org_id, "updated_at": mapping.get("updated_at"),
                 "credential_version": mapping.get("credential_version")},
                {"$set": changes},
            )
            if not updated.matched_count:
                raise HTTPException(409, "The WhatsApp integration changed while you were editing")
        else:
            await db.whatsapp_integrations.insert_one({"_id": org_id, **changes})
    except DuplicateKeyError:
        raise HTTPException(409, "The external tenant or credential reference is already assigned") from None

    org_settings = org.get("settings") or {}
    if data.rent_notifications is not None:
        synced_policy = _sync_rent_policy(data.rent_notifications.model_dump(), data.enabled_events)
        if data.enabled_events is None and isinstance((mapping or {}).get("enabled_events"), dict):
            next_enabled = {**(mapping.get("enabled_events") or {})}
            for stage in ("upcoming", "due_today", "overdue", "follow_up"):
                ev = f"rent.reminder.{stage}"
                if ev in next_enabled:
                    next_enabled[ev] = bool((synced_policy.get(stage) or {}).get("enabled"))
            if "rent.payment.confirmed" in next_enabled:
                next_enabled["rent.payment.confirmed"] = bool(synced_policy.get("payment_confirmation"))
            await db.whatsapp_integrations.update_one(
                {"_id": org_id},
                {"$set": {"enabled_events": next_enabled, "updated_at": utcnow()}},
            )
        await db.organizations.update_one(
            {"_id": ObjectId(org_id)},
            {"$set": {"settings.whatsapp_rent_notifications": synced_policy, "updated_at": utcnow()}},
        )
    elif data.enabled_events is not None and "whatsapp_rent_notifications" in org_settings:
        existing_policy = WhatsAppRentNotifications.model_validate(
            org_settings.get("whatsapp_rent_notifications") or {}
        ).model_dump()
        synced_policy = _sync_rent_policy(existing_policy, data.enabled_events)
        await db.organizations.update_one(
            {"_id": ObjectId(org_id)},
            {"$set": {"settings.whatsapp_rent_notifications": synced_policy, "updated_at": utcnow()}},
        )

    latest = await db.whatsapp_integrations.find_one({"_id": org_id})
    readiness = integration_readiness_summary(org, latest, global_delivery_enabled=settings.WHATSAPP_DELIVERY_ENABLED)
    return {"success": True, "verified": readiness["verified"], "readiness": serialize_doc(readiness)}


async def configured_mapping(db, org_id):
    await require_organization(db, org_id)
    mapping = await db.whatsapp_integrations.find_one({"_id": str(ObjectId(org_id))})
    secret = resolve_credential(mapping)
    if not mapping or not secret:
        raise HTTPException(409, "Configure the organization integration and provision its backend credential")
    return mapping, secret


@router.post(ADMIN_PATH + "/sync")
@router.post(ADMIN_PATH + "/verify")
async def sync_integration(org_id: str, admin=Depends(require_super_admin), db=Depends(get_db)):
    """Trigger immediate automatic event discovery, compatibility validation, and readiness check."""
    await configured_mapping(db, org_id)
    canonical_org_id = str(ObjectId(org_id))
    readiness = await sync_organization_events(db, canonical_org_id, force=True)
    updated = await db.whatsapp_integrations.find_one({"_id": canonical_org_id}, {"event_registry": 1}) or {}
    return {
        "success": True,
        "verified": readiness["verified"],
        "readiness": serialize_doc(readiness),
        "event_registry": [serialize_doc(item) for item in (updated.get("event_registry") or [])],
    }


@router.get(ADMIN_PATH + "/platform/{operation}")
async def inspect_platform(
    org_id: str, operation: Literal["templates", "events", "usage", "health"],
    admin=Depends(require_super_admin), db=Depends(get_db),
):
    mapping, secret = await configured_mapping(db, org_id)
    try:
        async with platform_http() as http:
            client = WhatsAppClient(http)
            result = await getattr(client, operation)(mapping, secret)
            if operation == "events":
                result = {
                    **result,
                    **analyze_discovered_events(
                        result.get("events", []),
                        legacy_events=mapping.get("legacy_events") or mapping.get("events"),
                        existing_registry=mapping.get("event_registry"),
                    ),
                }
            return result
    except (PlatformError, httpx.TransportError):
        raise HTTPException(502, "The central platform request failed") from None



class RecipientSettings(BaseModel):
    enabled: bool
    phone: str | None = Field(default=None, max_length=30)
    consent_source: str | None = Field(default=None, max_length=100)
    consent_reference: str | None = Field(default=None, max_length=200)


@router.put(ADMIN_PATH + "/recipients/{role}/{recipient_id}")
async def configure_recipient(
    org_id: str, role: Literal["tenant", "owner", "applicant"], recipient_id: str, data: RecipientSettings,
    admin=Depends(require_super_admin), db=Depends(get_db),
):
    await require_organization(db, org_id)
    if not ObjectId.is_valid(recipient_id):
        raise HTTPException(404, "Recipient not found")
    org_id = str(ObjectId(org_id))
    identifier = ObjectId(recipient_id)
    collections = {"tenant": "tenants", "owner": "users", "applicant": "room_bookings"}
    scope = {"_id": identifier, "organization_id": org_id}
    if role == "owner":
        scope["role"] = "owner"
        primary = await db.organizations.find_one({"_id": ObjectId(org_id), "owner_user_id": str(identifier)}, {"_id": 1})
        if primary:
            scope["organization_id"] = {"$in": [org_id, None]}
    recipient = await db[collections[role]].find_one(scope, {"phone": 1})
    if not recipient:
        raise HTTPException(404, "Recipient not found")
    phone = normalize_phone(recipient.get("phone"))
    if data.enabled and (not phone or normalize_phone(data.phone) != phone):
        raise HTTPException(422, "The verified phone must match the current recipient phone")
    now = utcnow()
    audit = {"enabled": data.enabled, "phone": phone, "at": now, "by": admin["id"],
             "source": data.consent_source, "reference": data.consent_reference}
    await db.whatsapp_recipients.update_one(
        {"organization_id": org_id, "role": role, "recipient_id": str(identifier)},
        {"$set": {"enabled": data.enabled, "phone": phone, "updated_at": now, "updated_by": admin["id"],
                  "consent_source": data.consent_source, "consent_reference": data.consent_reference},
         "$push": {"history": {"$each": [audit], "$slice": -100}}},
        upsert=True,
    )
    return {"success": True, "enabled": data.enabled}


@router.get("/whatsapp/deliveries")
async def list_deliveries(
    property_id: str | None = None,
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=100),
    owner=Depends(require_owner),
    db=Depends(get_db),
):
    query = {"organization_id": owner["organization_id"]}
    if property_id:
        if not ObjectId.is_valid(property_id):
            raise HTTPException(404, "Property not found")
        property_id = str(ObjectId(property_id))
        if not await db.properties.find_one({**query, "_id": ObjectId(property_id)}, {"_id": 1}):
            raise HTTPException(404, "Property not found")
        query["$or"] = [{"property_id": property_id}, {"source_property_id": property_id}]
    projection = {field: 1 for field in (
        "event", "central_event", "rule_id", "rule_name", "role", "recipient_id",
        "stage", "state", "reason", "reason_detail", "property_id", "source_property_id", "unit_id", "source_id",
        "attempts", "created_at", "accepted_at", "last_attempt_at", "request_id", "request_status",
        "message_id", "delivery_status", "tracked_at", "execution_status", "callback_status",
        "correlation_id", "error_code", "http_status", "invalid_fields", "outcome_uncertain",
        "reconciliation_required", "tracking_status",
    )}
    rows = await db.whatsapp_outbox.find(query, projection).sort(
        [("created_at", -1), ("_id", -1)],
    ).skip((page - 1) * limit).limit(limit + 1).to_list(limit + 1)
    from app.services.whatsapp_delivery import delivery_reason_detail
    serialized = []
    for row in rows[:limit]:
        item = serialize_doc(row)
        if item.get("reason") and not item.get("reason_detail"):
            item["reason_detail"] = delivery_reason_detail(
                item.get("reason"),
                invalid_fields=item.get("invalid_fields"),
                http_status=item.get("http_status"),
            )
        serialized.append(item)
    return {"data": serialized, "has_next": len(rows) > limit}


@router.get(ADMIN_PATH + "/recipients")
async def recipient_directory(
    org_id: str, role: Literal["tenant", "owner", "applicant"] = "tenant",
    search: str = Query(default="", max_length=100), page: int = Query(default=1, ge=1),
    admin=Depends(require_super_admin), db=Depends(get_db),
):
    import re
    await require_organization(db, org_id)
    org_id = str(ObjectId(org_id))
    query = {"organization_id": org_id}
    collection = {"tenant": "tenants", "owner": "users", "applicant": "room_bookings"}[role]
    if role == "owner":
        org = await db.organizations.find_one({"_id": ObjectId(org_id)}, {"owner_user_id": 1})
        primary = org.get("owner_user_id")
        query = {"role": "owner", "$or": [{"organization_id": org_id}]}
        if ObjectId.is_valid(primary):
            query["$or"].append({"_id": ObjectId(primary), "organization_id": None})
    if search:
        query["full_name"] = {"$regex": re.escape(search), "$options": "i"}
    rows = await db[collection].find(query, {"full_name": 1, "phone": 1, "email": 1, "property_id": 1, "unit_id": 1}).sort("_id", 1).skip((page - 1) * 50).limit(51).to_list(51)
    prop_ids: set[ObjectId] = set()
    unit_ids: set[ObjectId] = set()
    tenant_assignment_map: dict[str, dict] = {}
    if role == "tenant" and rows[:50]:
        tenant_ids = [str(row["_id"]) for row in rows[:50]]
        async for a in db.tenant_assignments.find(
            {"organization_id": org_id, "tenant_id": {"$in": tenant_ids}, "is_active": True},
            {"tenant_id": 1, "property_id": 1, "unit_id": 1},
        ):
            tenant_assignment_map.setdefault(a["tenant_id"], a)
    for row in rows[:50]:
        assign = tenant_assignment_map.get(str(row["_id"]), {}) if role == "tenant" else {}
        pid = row.get("property_id") or assign.get("property_id")
        uid = row.get("unit_id") or assign.get("unit_id")
        if ObjectId.is_valid(pid):
            prop_ids.add(ObjectId(pid))
        if ObjectId.is_valid(uid):
            unit_ids.add(ObjectId(uid))
    prop_names = {
        str(p["_id"]): p.get("name")
        async for p in db.properties.find({"_id": {"$in": list(prop_ids)}, "organization_id": org_id}, {"name": 1})
    } if prop_ids else {}
    unit_labels = {}
    if unit_ids:
        async for u in db.units.find({"_id": {"$in": list(unit_ids)}, "organization_id": org_id}, {"unit_number": 1, "room_number": 1, "bed_number": 1}):
            lbl = u.get("unit_number")
            if u.get("room_number") and u.get("bed_number"):
                lbl = f"{u['room_number']} / {u['bed_number']}"
            unit_labels[str(u["_id"])] = lbl
    result = []
    for row in rows[:50]:
        rid = str(row["_id"])
        consent = await db.whatsapp_recipients.find_one({"organization_id": org_id, "role": role, "recipient_id": rid}) or {}
        norm_phone = normalize_phone(row.get("phone"))
        is_opted = consent.get("enabled") is True and consent.get("phone") == norm_phone
        if not norm_phone:
            consent_status = "invalid_phone"
        elif is_opted:
            consent_status = "opted_in"
        elif consent.get("enabled") is True and consent.get("phone") != norm_phone:
            consent_status = "phone_changed"
        elif consent:
            consent_status = "disabled"
        else:
            consent_status = "not_opted_in"
        assign = tenant_assignment_map.get(rid, {}) if role == "tenant" else {}
        pid = row.get("property_id") or assign.get("property_id")
        uid = row.get("unit_id") or assign.get("unit_id")
        result.append({
            "id": rid, "full_name": row.get("full_name"), "phone": row.get("phone"),
            "email": row.get("email"),
            "property_name": prop_names.get(pid) if pid else None,
            "unit_label": unit_labels.get(uid) if uid else None,
            "consent_status": consent_status,
            "enabled": is_opted,
            **{key: consent.get(key) for key in ("updated_at", "consent_source", "consent_reference")},
        })
    return {"data": result, "has_next": len(rows) > 50}


@router.get(ADMIN_PATH + "/deliveries")
async def admin_deliveries(
    org_id: str, property_id: str | None = None, page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=100), admin=Depends(require_super_admin), db=Depends(get_db),
):
    await require_organization(db, org_id)
    return await list_deliveries(property_id, page, limit, {"organization_id": str(ObjectId(org_id))}, db)
