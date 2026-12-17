from fastapi import APIRouter, Depends, HTTPException, Query, Request
from app.database.connection import get_db
from app.api.dependencies.auth import require_super_admin, log_audit_event
from app.services.whatsapp_credentials import (
    credential_configured,
    integration_readiness_summary,
    prepare_credential,
    save_credential,
    sync_organization_events,
)
from app.services.whatsapp_events import PENDING as WHATSAPP_PENDING, SOURCES as WHATSAPP_SOURCES
from pymongo.errors import DuplicateKeyError
from app.schemas.organization import (
    WhatsAppRentNotifications,
    OrganizationCreate,
    OrganizationUpdate,
    OrganizationStatusUpdate,
    OwnerCreate,
    OwnerUpdate,
    OwnerPasswordReset,
    PlatformSettingsUpdate,
)
from app.models.enums import UserRole, OrganizationStatus, OrganizationPlan, AuditAction
from app.core.security import hash_password
from app.utils.helpers import utcnow, serialize_doc
from bson import ObjectId
from pydantic import ValidationError
from pymongo import ReturnDocument
from typing import Optional
import secrets

router = APIRouter(prefix="/super-admin", tags=["Super Admin"])


async def _suppress_stale_whatsapp_queue(db, organization_id: str, reason: str, now) -> None:
    """Suppress pending/retry outbox items and clear un-drained business intents on org WhatsApp transitions."""
    await db.whatsapp_outbox.update_many(
        {"organization_id": organization_id, "state": {"$in": ["queued", "retry", "sending"]}},
        {"$set": {"state": "suppressed", "reason": reason, "suppressed_at": now}, "$unset": {"lease_token": ""}},
    )
    for collection in WHATSAPP_SOURCES:
        await db[collection].update_many(
            {"organization_id": organization_id, f"{WHATSAPP_PENDING}.0": {"$exists": True}},
            {"$set": {WHATSAPP_PENDING: []}},
        )


# ================================================
# 1. PLATFORM DASHBOARD & ANALYTICS
# ================================================

@router.get("/dashboard")
async def super_admin_dashboard(
    current_admin=Depends(require_super_admin),
    db=Depends(get_db),
):
    total_orgs = await db.organizations.count_documents({})
    active_orgs = await db.organizations.count_documents({"status": OrganizationStatus.ACTIVE})
    suspended_orgs = await db.organizations.count_documents({"status": OrganizationStatus.SUSPENDED})
    total_owners = await db.users.count_documents({"role": UserRole.OWNER})
    total_properties = await db.properties.count_documents({})
    total_units = await db.units.count_documents({})
    occupied_units = await db.units.count_documents({"status": "occupied"})
    total_tenants = await db.tenants.count_documents({})

    # Aggregate platform collected revenue
    pipeline = [{"$group": {"_id": None, "total": {"$sum": "$amount"}}}]
    pay_res = await db.payments.aggregate(pipeline).to_list(1)
    platform_collected = pay_res[0]["total"] if pay_res else 0

    # Recent Audit Logs
    audit_logs_raw = await db.audit_logs.find({}).sort("created_at", -1).limit(6).to_list(None)
    audit_logs = [serialize_doc(a) for a in audit_logs_raw]
    for a in audit_logs:
        a["id"] = a.pop("_id", a.get("id"))

    # Recent Organizations
    recent_orgs_raw = await db.organizations.find({}).sort("created_at", -1).limit(5).to_list(None)
    recent_orgs = []
    for org in recent_orgs_raw:
        data = serialize_doc(org)
        data["id"] = data.pop("_id", data.get("id"))
        owner = await db.users.find_one({"_id": ObjectId(org.get("owner_user_id"))}) if org.get("owner_user_id") else None
        data["owner_name"] = owner.get("full_name") if owner else "Unassigned"
        data["properties_count"] = await db.properties.count_documents({"organization_id": data["id"]})
        data["units_count"] = await db.units.count_documents({"organization_id": data["id"]})
        data["tenants_count"] = await db.tenants.count_documents({"organization_id": data["id"]})
        recent_orgs.append(data)

    return {
        "success": True,
        "data": {
            "stats": {
                "total_organizations": total_orgs,
                "active_organizations": active_orgs,
                "suspended_organizations": suspended_orgs,
                "total_owners": total_owners,
                "total_properties": total_properties,
                "total_units": total_units,
                "occupied_units": occupied_units,
                "total_tenants": total_tenants,
                "platform_collected_revenue": platform_collected,
            },
            "recent_organizations": recent_orgs,
            "recent_audit_logs": audit_logs,
        },
    }


# ================================================
# 2. ORGANIZATION MANAGEMENT
# ================================================

@router.get("/organizations")
async def list_organizations(
    status: Optional[str] = None,
    plan: Optional[str] = None,
    search: Optional[str] = None,
    page: int = 1,
    per_page: int = 20,
    current_admin=Depends(require_super_admin),
    db=Depends(get_db),
):
    flt = {}
    if status:
        flt["status"] = status
    if plan:
        flt["plan"] = plan
    if search:
        flt["$or"] = [
            {"name": {"$regex": search, "$options": "i"}},
            {"organization_code": {"$regex": search, "$options": "i"}},
        ]

    total = await db.organizations.count_documents(flt)
    orgs_cursor = db.organizations.find(flt).sort("created_at", -1).skip((page - 1) * per_page).limit(per_page)
    orgs_raw = await orgs_cursor.to_list(None)

    mappings = {
        row["_id"]: row async for row in db.whatsapp_integrations.find(
            {"_id": {"$in": [str(org["_id"]) for org in orgs_raw]}},
            {
                "encrypted_api_key": 1, "credential_ref": 1, "external_tenant_id": 1,
                "verified": 1, "verified_at": 1, "integration_status": 1, "status_label": 1,
                "status_reason": 1, "connection_status": 1, "discovered_count": 1,
                "compatible_count": 1, "incompatible_count": 1, "unsupported_count": 1,
                "last_synced_at": 1, "sync_expires_at": 1, "sync_error": 1,
                "migration_status": 1, "migration_warnings": 1, "events": 1,
            },
        )
    }
    result = []
    for org in orgs_raw:
        data = serialize_doc(org)
        org_id = str(data.pop("_id", data.get("id")))
        data["id"] = org_id
        mapping = mappings.get(org_id)
        readiness = integration_readiness_summary(org, mapping)
        data["whatsapp_key_configured"] = readiness["key_configured"]
        data["whatsapp_external_tenant_id"] = readiness["external_tenant_id"]
        data["whatsapp_verified"] = readiness["verified"]
        data["whatsapp_verified_at"] = readiness["verified_at"]
        data["whatsapp_integration_status"] = readiness["integration_status"]
        data["whatsapp_status_label"] = readiness["status_label"]
        data["whatsapp_status_reason"] = readiness["status_reason"]
        data["whatsapp_discovered_count"] = readiness["discovered_count"]
        data["whatsapp_compatible_count"] = readiness["compatible_count"]
        data["whatsapp_incompatible_count"] = readiness["incompatible_count"]
        data["whatsapp_last_synced_at"] = readiness["last_synced_at"]
        data["whatsapp_live_delivery_ready"] = readiness["live_delivery_ready"]

        # Attach Owner info
        if data.get("owner_user_id"):
            try:
                owner = await db.users.find_one({"_id": ObjectId(data["owner_user_id"])})
                data["owner_name"] = owner.get("full_name") if owner else None
                data["owner_email"] = owner.get("email") if owner else None
                data["owner_phone"] = owner.get("phone") if owner else None
            except Exception:
                pass

        # Counts
        data["buildings_count"] = await db.properties.count_documents({"organization_id": org_id})
        data["units_count"] = await db.units.count_documents({"organization_id": org_id})
        data["tenants_count"] = await db.tenants.count_documents({"organization_id": org_id})
        result.append(data)

    return {"success": True, "data": result, "total": total, "page": page, "per_page": per_page}


@router.post("/organizations")
async def create_organization(
    data: OrganizationCreate,
    request: Request,
    current_admin=Depends(require_super_admin),
    db=Depends(get_db),
):
    client_code = data.organization_code.upper().strip()
    if len(client_code) < 2:
        raise HTTPException(422, "Client Code must contain at least two characters")
    if await db.organizations.find_one({"organization_code": client_code}):
        raise HTTPException(400, "Organization code already exists")

    org_id = ObjectId()
    owner = None
    if data.owner_email and data.owner_password and data.owner_name:
        email = data.owner_email.lower().strip()
        if await db.users.find_one({"email": email}):
            raise HTTPException(400, "Owner email is already registered")
        owner = {
            "_id": ObjectId(), "email": email, "hashed_password": hash_password(data.owner_password),
            "full_name": data.owner_name, "phone": data.owner_phone or "", "role": UserRole.OWNER,
            "organization_id": str(org_id), "is_active": True, "created_at": utcnow(), "updated_at": utcnow(),
        }

    enabled = data.settings.feature_whatsapp
    if data.whatsapp_api_key is not None and not enabled:
        raise HTTPException(422, "Enable WhatsApp Alerts before setting its API key")
    credential = await prepare_credential(
        str(org_id), client_code, data.whatsapp_api_key,
        external_tenant_id=data.whatsapp_external_tenant_id,
    ) if enabled else None

    org_doc = {
        "_id": org_id,
        "name": data.name,
        "organization_code": client_code,
        "owner_user_id": str(owner["_id"]) if owner else None,
        "contact_details": data.contact_details.model_dump() if data.contact_details else {},
        "status": OrganizationStatus.ACTIVE,
        "plan": data.plan,
        "logo_image": data.logo_image,
        "settings": {
            "allow_tenant_portal": True,
            "rent_grace_period_days": 5,
            "feature_whatsapp": enabled,
            **({"whatsapp_enabled_at": utcnow()} if enabled else {}),
            **({"whatsapp_rent_notifications": data.settings.whatsapp_rent_notifications.model_dump()} if data.settings.whatsapp_rent_notifications else {}),
        },
        "created_at": utcnow(),
        "updated_at": utcnow(),
    }
    try:
        if credential:
            await save_credential(db, str(org_id), credential)
        if owner:
            await db.users.insert_one(owner)
        await db.organizations.insert_one(org_doc)
    except Exception as error:
        if not await db.organizations.find_one({"_id": org_id}, {"_id": 1}):
            if owner:
                await db.users.delete_one({"_id": owner["_id"], "organization_id": str(org_id)})
            if credential:
                await db.whatsapp_integrations.delete_one({
                    "_id": str(org_id), "credential_version": credential["credential_version"],
                })
            if isinstance(error, DuplicateKeyError):
                raise HTTPException(409, "Organization code or owner email is already registered") from None
            raise

    readiness = None
    if enabled and credential:
        readiness = await sync_organization_events(db, str(org_id), force=True)

    # Audit log
    await log_audit_event(
        db=db,
        actor_user_id=current_admin["id"],
        actor_email=current_admin["email"],
        action=AuditAction.ORG_CREATED,
        organization_id=str(org_id),
        resource_type="organization",
        resource_id=str(org_id),
        details={"name": data.name, "code": data.organization_code, "plan": data.plan},
        ip_address=request.client.host if request.client else None,
    )

    return {
        "success": True,
        "message": "Organization created successfully",
        "data": {
            "id": str(org_id),
            "organization_code": org_doc["organization_code"],
            **({"whatsapp_integration_status": readiness["integration_status"],
                "whatsapp_status_label": readiness["status_label"],
                "whatsapp_discovered_count": readiness["discovered_count"],
                "whatsapp_compatible_count": readiness["compatible_count"]} if readiness else {}),
        },
    }


@router.get("/organizations/{org_id}")
async def get_organization(
    org_id: str,
    current_admin=Depends(require_super_admin),
    db=Depends(get_db),
):
    try:
        org = await db.organizations.find_one({"_id": ObjectId(org_id)})
    except Exception:
        raise HTTPException(status_code=404, detail="Organization not found")

    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    data = serialize_doc(org)
    data["id"] = data.pop("_id", data.get("id"))

    mapping = await db.whatsapp_integrations.find_one(
        {"_id": str(org["_id"])},
        {
            "encrypted_api_key": 1, "credential_ref": 1, "external_tenant_id": 1,
            "verified": 1, "verified_at": 1, "integration_status": 1, "status_label": 1,
            "status_reason": 1, "connection_status": 1, "discovered_count": 1,
            "compatible_count": 1, "incompatible_count": 1, "unsupported_count": 1,
            "last_synced_at": 1, "sync_expires_at": 1, "sync_error": 1,
            "migration_status": 1, "migration_warnings": 1, "events": 1,
        },
    )
    readiness = integration_readiness_summary(org, mapping)
    data["whatsapp_key_configured"] = readiness["key_configured"]
    data["whatsapp_external_tenant_id"] = readiness["external_tenant_id"]
    data["whatsapp_verified"] = readiness["verified"]
    data["whatsapp_verified_at"] = readiness["verified_at"]
    data["whatsapp_integration_status"] = readiness["integration_status"]
    data["whatsapp_status_label"] = readiness["status_label"]
    data["whatsapp_status_reason"] = readiness["status_reason"]
    data["whatsapp_discovered_count"] = readiness["discovered_count"]
    data["whatsapp_compatible_count"] = readiness["compatible_count"]
    data["whatsapp_incompatible_count"] = readiness["incompatible_count"]
    data["whatsapp_last_synced_at"] = readiness["last_synced_at"]
    data["whatsapp_live_delivery_ready"] = readiness["live_delivery_ready"]

    # Owner details
    if data.get("owner_user_id"):
        owner = await db.users.find_one({"_id": ObjectId(data["owner_user_id"])})
        if owner:
            data["owner"] = {
                "id": str(owner["_id"]),
                "full_name": owner.get("full_name"),
                "email": owner.get("email"),
                "phone": owner.get("phone"),
                "is_active": owner.get("is_active"),
            }

    # Entity counts
    data["buildings_count"] = await db.properties.count_documents({"organization_id": org_id})
    data["units_count"] = await db.units.count_documents({"organization_id": org_id})
    data["tenants_count"] = await db.tenants.count_documents({"organization_id": org_id})
    data["invoices_count"] = await db.rent_invoices.count_documents({"organization_id": org_id})

    # Recent buildings
    buildings_raw = await db.properties.find({"organization_id": org_id}).limit(5).to_list(None)
    data["buildings"] = [serialize_doc(b) for b in buildings_raw]

    return {"success": True, "data": data}


@router.put("/organizations/{org_id}")
async def update_organization(
    org_id: str,
    data: OrganizationUpdate,
    request: Request,
    current_admin=Depends(require_super_admin),
    db=Depends(get_db),
):
    try:
        org = await db.organizations.find_one({"_id": ObjectId(org_id)})
    except Exception:
        raise HTTPException(status_code=404, detail="Organization not found")

    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    updates = {
        k: v for k, v in data.model_dump(exclude_unset=True).items()
        if v is not None or k == "logo_image"
    }
    patch_settings = updates.pop("settings", None) or {}
    if patch_settings:
        if any(not key or "." in key or key.startswith("$") for key in patch_settings):
            raise HTTPException(422, "Invalid organization setting name")
        if patch_settings.keys() & {"whatsapp_api_key", "encrypted_api_key", "credential_ref"}:
            raise HTTPException(422, "Supply the WhatsApp API key through its dedicated field")
        if "feature_whatsapp" in patch_settings and not isinstance(patch_settings["feature_whatsapp"], bool):
            raise HTTPException(422, "WhatsApp setting must be a boolean")
        if "whatsapp_rent_notifications" in patch_settings:
            incoming = patch_settings["whatsapp_rent_notifications"]
            if not isinstance(incoming, dict):
                raise HTTPException(422, "WhatsApp rent notification settings must be an object")
            saved = (org.get("settings") or {}).get("whatsapp_rent_notifications", {})
            defaults = WhatsAppRentNotifications().model_dump()
            merged = {**defaults, **saved}
            for key, value in incoming.items():
                if key in ("upcoming", "due_today", "overdue", "follow_up") and isinstance(value, dict):
                    value = {**merged[key], **value}
                merged[key] = value
            try:
                policy = WhatsAppRentNotifications.model_validate(merged)
            except ValidationError as error:
                raise HTTPException(422, error.errors(include_context=False, include_url=False, include_input=False)) from None
            patch_settings["whatsapp_rent_notifications"] = policy.model_dump()
        updates.update({f"settings.{key}": value for key, value in patch_settings.items()})
    was_enabled = (org.get("settings") or {}).get("feature_whatsapp") is True
    enabled = patch_settings.get("feature_whatsapp", was_enabled)
    if (data.whatsapp_api_key is not None or data.whatsapp_external_tenant_id is not None) and not enabled:
        raise HTTPException(422, "Enable WhatsApp Alerts before setting its API key")
    credential_updated = False
    if enabled and (not was_enabled or data.whatsapp_api_key is not None or data.whatsapp_external_tenant_id is not None):
        organization_id = str(org["_id"])
        mapping = await db.whatsapp_integrations.find_one({"_id": organization_id})
        credential = await prepare_credential(
            organization_id, org["organization_code"], data.whatsapp_api_key, mapping,
            external_tenant_id=data.whatsapp_external_tenant_id,
        )
        if credential:
            await save_credential(db, organization_id, credential, mapping)
            credential_updated = True

    if updates:
        transition_now = utcnow()
        organization_id = str(org["_id"])
        if "feature_whatsapp" in patch_settings and not enabled:
            await _suppress_stale_whatsapp_queue(db, organization_id, "organization_disabled", transition_now)
        elif "feature_whatsapp" in patch_settings and enabled and not was_enabled:
            updates["settings.whatsapp_enabled_at"] = transition_now
            await _suppress_stale_whatsapp_queue(db, organization_id, "stale_before_org_activation", transition_now)
        updates["updated_at"] = transition_now
        await db.organizations.update_one({"_id": org["_id"]}, {"$set": updates})

    if enabled and (not was_enabled or credential_updated):
        await sync_organization_events(db, str(org["_id"]), force=True)
    elif "feature_whatsapp" in patch_settings and not enabled:
        await sync_organization_events(db, str(org["_id"]), force=True)

    # Audit log
    await log_audit_event(
        db=db,
        actor_user_id=current_admin["id"],
        actor_email=current_admin["email"],
        action=AuditAction.ORG_PLAN_UPDATED if "plan" in updates else AuditAction.ORG_STATUS_UPDATED,
        organization_id=org_id,
        resource_type="organization",
        resource_id=org_id,
        details=updates,
        ip_address=request.client.host if request.client else None,
    )

    return {"success": True, "message": "Organization updated successfully"}


@router.put("/organizations/{org_id}/status")
async def update_organization_status(
    org_id: str,
    data: OrganizationStatusUpdate,
    request: Request,
    current_admin=Depends(require_super_admin),
    db=Depends(get_db),
):
    try:
        org = await db.organizations.find_one({"_id": ObjectId(org_id)})
    except Exception:
        raise HTTPException(status_code=404, detail="Organization not found")

    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    await db.organizations.update_one(
        {"_id": ObjectId(org_id)},
        {"$set": {"status": data.status, "status_reason": data.reason, "updated_at": utcnow()}},
    )

    # If suspended, disable owner account login flag if necessary or keep active for read-only
    await log_audit_event(
        db=db,
        actor_user_id=current_admin["id"],
        actor_email=current_admin["email"],
        action=AuditAction.ORG_STATUS_UPDATED,
        organization_id=org_id,
        resource_type="organization",
        resource_id=org_id,
        details={"previous_status": org.get("status"), "new_status": data.status, "reason": data.reason},
        ip_address=request.client.host if request.client else None,
    )

    return {"success": True, "message": f"Organization status updated to {data.status.upper()}"}


# ================================================
# 3. OWNER USER PROVISIONING & MANAGEMENT
# ================================================

@router.get("/owners")
async def list_owners(
    organization_id: Optional[str] = None,
    search: Optional[str] = None,
    page: int = 1,
    per_page: int = 20,
    current_admin=Depends(require_super_admin),
    db=Depends(get_db),
):
    flt = {"role": UserRole.OWNER}
    if organization_id:
        flt["organization_id"] = organization_id
    if search:
        flt["$or"] = [
            {"full_name": {"$regex": search, "$options": "i"}},
            {"email": {"$regex": search, "$options": "i"}},
            {"phone": {"$regex": search, "$options": "i"}},
        ]

    total = await db.users.count_documents(flt)
    owner_fields = {
        "email": 1, "username": 1, "full_name": 1, "phone": 1, "role": 1,
        "organization_id": 1, "is_active": 1, "profile_photo": 1,
        "created_at": 1, "updated_at": 1, "last_login": 1,
        "logo_image": 1, "portal_link_key": 1,
    }
    owners_raw = await (
        db.users.find(flt, owner_fields)
        .sort("created_at", -1)
        .skip((page - 1) * per_page)
        .limit(per_page)
        .to_list(None)
    )

    result = []
    for u in owners_raw:
        data = serialize_doc(u)
        data["id"] = data.pop("_id", data.get("id"))
        organization_id = data.get("organization_id")
        if ObjectId.is_valid(organization_id):
            org = await db.organizations.find_one(
                {"_id": ObjectId(organization_id)},
                {"name": 1, "status": 1},
            )
            data["organization_name"] = org.get("name") if org else None
            data["organization_status"] = org.get("status") if org else None
        result.append(data)

    return {"success": True, "data": result, "total": total, "page": page, "per_page": per_page}


@router.post("/owners")
async def create_owner(
    data: OwnerCreate,
    request: Request,
    current_admin=Depends(require_super_admin),
    db=Depends(get_db),
):
    # Verify organization exists
    try:
        org = await db.organizations.find_one({"_id": ObjectId(data.organization_id)})
    except Exception:
        raise HTTPException(status_code=404, detail="Organization not found")

    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    existing = await db.users.find_one({"email": data.email.lower().strip()})
    if existing:
        raise HTTPException(status_code=400, detail="User with this email already exists")

    new_user = {
        "_id": ObjectId(),
        "email": data.email.lower().strip(),
        "hashed_password": hash_password(data.password),
        "full_name": data.full_name,
        "logo_image": data.logo_image,
        "phone": data.phone,
        "role": UserRole.OWNER,
        "organization_id": data.organization_id,
        "is_active": True,
        "created_at": utcnow(),
        "updated_at": utcnow(),
    }
    await db.users.insert_one(new_user)
    owner_id = str(new_user["_id"])

    # If organization has no owner_user_id, link it
    if not org.get("owner_user_id"):
        await db.organizations.update_one(
            {"_id": ObjectId(data.organization_id)},
            {"$set": {"owner_user_id": owner_id, "updated_at": utcnow()}},
        )

    await log_audit_event(
        db=db,
        actor_user_id=current_admin["id"],
        actor_email=current_admin["email"],
        action=AuditAction.OWNER_PROVISIONED,
        organization_id=data.organization_id,
        resource_type="user",
        resource_id=owner_id,
        details={"name": data.full_name, "email": data.email, "organization_id": data.organization_id},
        ip_address=request.client.host if request.client else None,
    )

    return {"success": True, "message": "Owner user provisioned successfully", "data": {"id": owner_id}}


@router.post("/owners/{owner_id}/portal-link")
async def get_or_create_owner_portal_link(
    owner_id: str,
    current_admin=Depends(require_super_admin),
    db=Depends(get_db),
):
    if not ObjectId.is_valid(owner_id):
        raise HTTPException(status_code=404, detail="Active owner not found")

    owner = await db.users.find_one_and_update(
        {"_id": ObjectId(owner_id), "role": UserRole.OWNER, "is_active": {"$ne": False}},
        [{"$set": {"portal_link_key": {"$ifNull": ["$portal_link_key", secrets.token_urlsafe(24)]}}}],
        projection={"portal_link_key": 1},
        return_document=ReturnDocument.AFTER,
    )
    if not owner:
        raise HTTPException(status_code=404, detail="Active owner not found")

    return {"success": True, "data": {"portal_link_key": owner["portal_link_key"]}}


@router.put("/owners/{owner_id}/reset-password")
async def reset_owner_password(
    owner_id: str,
    data: OwnerPasswordReset,
    request: Request,
    current_admin=Depends(require_super_admin),
    db=Depends(get_db),
):
    try:
        user = await db.users.find_one({"_id": ObjectId(owner_id), "role": UserRole.OWNER})
    except Exception:
        raise HTTPException(status_code=404, detail="Owner not found")

    if not user:
        raise HTTPException(status_code=404, detail="Owner not found")

    await db.users.update_one(
        {"_id": ObjectId(owner_id)},
        {"$set": {"hashed_password": hash_password(data.new_password), "updated_at": utcnow()}},
    )

    await log_audit_event(
        db=db,
        actor_user_id=current_admin["id"],
        actor_email=current_admin["email"],
        action=AuditAction.OWNER_PASSWORD_RESET,
        organization_id=user.get("organization_id"),
        resource_type="user",
        resource_id=owner_id,
        details={"owner_email": user.get("email")},
        ip_address=request.client.host if request.client else None,
    )

    return {"success": True, "message": "Owner password reset successfully"}


@router.put("/owners/{owner_id}")
async def update_owner(
    owner_id: str,
    data: OwnerUpdate,
    request: Request,
    current_admin=Depends(require_super_admin),
    db=Depends(get_db),
):
    try:
        user = await db.users.find_one({"_id": ObjectId(owner_id), "role": UserRole.OWNER})
    except Exception:
        raise HTTPException(status_code=404, detail="Owner not found")

    if not user:
        raise HTTPException(status_code=404, detail="Owner not found")

    updates = {
        k: v for k, v in data.model_dump(exclude_unset=True).items()
        if v is not None or k == "logo_image"
    }
    if "email" in updates:
        updates["email"] = updates["email"].lower().strip()
        existing = await db.users.find_one({"email": updates["email"], "_id": {"$ne": ObjectId(owner_id)}})
        if existing:
            raise HTTPException(status_code=400, detail="Email is already in use by another user")

    updates["updated_at"] = utcnow()

    await db.users.update_one(
        {"_id": ObjectId(owner_id)},
        {"$set": updates},
    )

    await log_audit_event(
        db=db,
        actor_user_id=current_admin["id"],
        actor_email=current_admin["email"],
        action=AuditAction.PLATFORM_SETTINGS_UPDATED,
        organization_id=updates.get("organization_id", user.get("organization_id")),
        resource_type="user",
        resource_id=owner_id,
        details={"owner_id": owner_id, "updated_fields": list(updates.keys())},
        ip_address=request.client.host if request.client else None,
    )

    return {"success": True, "message": "Owner account updated successfully"}


# ================================================
# 4. AUDIT LOGS
# ================================================

@router.get("/audit-logs")
async def list_audit_logs(
    organization_id: Optional[str] = None,
    action: Optional[str] = None,
    page: int = 1,
    per_page: int = 50,
    current_admin=Depends(require_super_admin),
    db=Depends(get_db),
):
    flt = {}
    if organization_id:
        flt["organization_id"] = organization_id
    if action:
        flt["action"] = action

    total = await db.audit_logs.count_documents(flt)
    logs_raw = await db.audit_logs.find(flt).sort("created_at", -1).skip((page - 1) * per_page).limit(per_page).to_list(None)

    result = []
    for a in logs_raw:
        data = serialize_doc(a)
        data["id"] = data.pop("_id", data.get("id"))
        result.append(data)

    return {"success": True, "data": result, "total": total, "page": page, "per_page": per_page}


# ================================================
# 5. PLATFORM SETTINGS
# ================================================

@router.get("/settings")
async def get_platform_settings(
    current_admin=Depends(require_super_admin),
    db=Depends(get_db),
):
    settings_doc = await db.platform_settings.find_one({"_id": "global_config"})
    if not settings_doc:
        settings_doc = {
            "allow_self_registration": False,
            "maintenance_mode": False,
            "max_buildings_per_org": 50,
            "support_email": "support@propertyhub.app",
            "platform_announcement": "",
        }
    else:
        settings_doc.pop("_id", None)
    return {"success": True, "data": settings_doc}


@router.put("/settings")
async def update_platform_settings(
    data: PlatformSettingsUpdate,
    request: Request,
    current_admin=Depends(require_super_admin),
    db=Depends(get_db),
):
    updates = {k: v for k, v in data.model_dump().items() if v is not None}
    updates["updated_at"] = utcnow()

    await db.platform_settings.update_one(
        {"_id": "global_config"},
        {"$set": updates},
        upsert=True,
    )

    await log_audit_event(
        db=db,
        actor_user_id=current_admin["id"],
        actor_email=current_admin["email"],
        action=AuditAction.PLATFORM_SETTINGS_UPDATED,
        resource_type="platform_settings",
        details=updates,
        ip_address=request.client.host if request.client else None,
    )

    return {"success": True, "message": "Platform settings updated successfully"}
