"""Administrative configuration and scoped outbound delivery history."""
from typing import Annotated, Literal

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query
import httpx
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError

from app.api.dependencies.auth import require_owner, require_super_admin
from app.database.connection import get_db
from app.services.whatsapp_client import PlatformError, WhatsAppClient, platform_http
from app.services.whatsapp_credentials import resolve_credential
from app.services.whatsapp_delivery import normalize_phone
from app.services.whatsapp_events import EVENT_FIELDS, incompatible_mapping
from app.utils.helpers import serialize_doc, utcnow

router = APIRouter(tags=["WhatsApp integration"])
ADMIN_PATH = "/super-admin/organizations/{org_id}/whatsapp"
EventName = Annotated[str, Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_.-]{0,99}$")]


class IntegrationSettings(BaseModel):
    external_tenant_id: str | None = Field(default=None, min_length=1, max_length=100)
    credential_ref: str | None = Field(default=None, pattern=r"^WHATSAPP_CREDENTIAL_[A-Z0-9_]+$", max_length=128)
    events: dict[str, EventName] = Field(default_factory=dict)


async def require_organization(db, org_id):
    if not ObjectId.is_valid(org_id) or not await db.organizations.find_one({"_id": ObjectId(org_id)}, {"_id": 1}):
        raise HTTPException(404, "Organization not found")


@router.get(ADMIN_PATH)
async def read_integration(org_id: str, admin=Depends(require_super_admin), db=Depends(get_db)):
    await require_organization(db, org_id)
    mapping = await db.whatsapp_integrations.find_one(
        {"_id": str(ObjectId(org_id))},
        {"_id": 0, "external_tenant_id": 1, "events": 1, "verified": 1, "verified_at": 1},
    )
    return {"success": True, "data": serialize_doc(mapping)}


@router.put(ADMIN_PATH)
async def configure_integration(
    org_id: str, data: IntegrationSettings, admin=Depends(require_super_admin), db=Depends(get_db),
):
    await require_organization(db, org_id)
    if data.events.keys() - EVENT_FIELDS.keys():
        raise HTTPException(422, "Unknown HousingApp WhatsApp event")
    org_id = str(ObjectId(org_id))
    mapping = await db.whatsapp_integrations.find_one({"_id": org_id})
    changes = {"events": data.events, "verified": False, "updated_at": utcnow()}
    if mapping and mapping.get("encrypted_api_key"):
        if data.external_tenant_id is not None or data.credential_ref is not None:
            raise HTTPException(422, "Manage the WhatsApp key in the organization editor")
    else:
        external_id = data.external_tenant_id or (mapping or {}).get("external_tenant_id")
        reference = data.credential_ref or (mapping or {}).get("credential_ref")
        if not external_id or not reference:
            raise HTTPException(422, "Configure the WhatsApp API key in the organization editor")
        changes.update(external_tenant_id=external_id, credential_ref=reference)
    try:
        if mapping:
            updated = await db.whatsapp_integrations.update_one(
                {"_id": org_id, "updated_at": mapping.get("updated_at"),
                 "credential_version": mapping.get("credential_version")},
                {"$set": changes, "$unset": {"verified_at": ""}},
            )
            if not updated.matched_count:
                raise HTTPException(409, "The WhatsApp integration changed while you were editing")
        else:
            await db.whatsapp_integrations.insert_one({"_id": org_id, **changes})
    except DuplicateKeyError:
        raise HTTPException(409, "The external tenant or credential reference is already assigned") from None
    return {"success": True, "verified": False}


async def configured_mapping(db, org_id):
    await require_organization(db, org_id)
    mapping = await db.whatsapp_integrations.find_one({"_id": str(ObjectId(org_id))})
    secret = resolve_credential(mapping)
    if not mapping or not secret:
        raise HTTPException(409, "Configure the organization integration and provision its backend credential")
    return mapping, secret


@router.post(ADMIN_PATH + "/verify")
async def verify_integration(org_id: str, admin=Depends(require_super_admin), db=Depends(get_db)):
    mapping, secret = await configured_mapping(db, org_id)
    if not mapping["events"]:
        raise HTTPException(422, "Configure at least one event mapping")
    try:
        async with platform_http() as http:
            client = WhatsAppClient(http)
            health = await client.health(mapping, secret)
            events = await client.events(mapping, secret)
    except (PlatformError, httpx.TransportError):
        raise HTTPException(502, "The central platform did not verify the integration") from None
    if mapping.get("encrypted_api_key") and health.get("external_tenant_id") != mapping["external_tenant_id"]:
        raise HTTPException(422, "The WhatsApp API key returned a different Client Code")
    if not (health.get("available") and health.get("whatsapp_enabled") and health.get("whatsapp_configured")):
        raise HTTPException(422, "The central WhatsApp tenant is unavailable or unconfigured")
    discovered = {event["event_name"]: event for event in events.get("events", []) if event.get("pinned_version")}
    missing = sorted(set(mapping["events"].values()) - discovered.keys())
    if missing:
        raise HTTPException(422, {"unverified_events": missing})
    incompatible = {
        event: sorted(fields)
        for event, remote in mapping["events"].items()
        if (fields := incompatible_mapping(event, discovered[remote].get("input_schema") or {}))
    }
    if incompatible:
        raise HTTPException(422, {"incompatible_event_fields": incompatible})
    result = await db.whatsapp_integrations.update_one(
        {"_id": mapping["_id"], "updated_at": mapping["updated_at"], "events": mapping["events"],
         "credential_ref": mapping.get("credential_ref"), "external_tenant_id": mapping["external_tenant_id"],
         "credential_version": mapping.get("credential_version")},
        {"$set": {"verified": True, "verified_at": utcnow()}},
    )
    if not result.matched_count:
        raise HTTPException(409, "The integration changed during verification")
    return {"success": True, "verified": True}


@router.get(ADMIN_PATH + "/platform/{operation}")
async def inspect_platform(
    org_id: str, operation: Literal["templates", "events", "usage", "health"],
    admin=Depends(require_super_admin), db=Depends(get_db),
):
    mapping, secret = await configured_mapping(db, org_id)
    try:
        async with platform_http() as http:
            client = WhatsAppClient(http)
            return await getattr(client, operation)(mapping, secret)
    except (PlatformError, httpx.TransportError):
        raise HTTPException(502, "The central platform request failed") from None



class RecipientSettings(BaseModel):
    enabled: bool
    phone: str | None = Field(default=None, max_length=30)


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
    await db.whatsapp_recipients.update_one(
        {"organization_id": org_id, "role": role, "recipient_id": str(identifier)},
        {"$set": {"enabled": data.enabled, "phone": phone, "updated_at": utcnow(), "updated_by": admin["id"]}},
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
        "event", "stage", "state", "reason", "property_id", "source_property_id", "unit_id", "source_id", "attempts", "created_at",
        "accepted_at", "last_attempt_at", "request_id", "request_status", "message_id", "delivery_status", "tracked_at",
    )}
    rows = await db.whatsapp_outbox.find(query, projection).sort(
        [("created_at", -1), ("_id", -1)],
    ).skip((page - 1) * limit).limit(limit + 1).to_list(limit + 1)
    return {"data": [serialize_doc(row) for row in rows[:limit]], "has_next": len(rows) > limit}
