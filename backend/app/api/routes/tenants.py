import secrets

from fastapi import APIRouter, Depends, HTTPException, Query, status
from app.schemas.tenant import (
    TenantCreate, TenantUpdate, TenantResponse,
    TenantAssignmentCreate, TenantPortalAccess, TenantVacate
)
from app.schemas.base import BaseResponse
from app.database.connection import get_db
from app.api.dependencies.auth import require_owner
from app.core.security import hash_password, password_policy_error, tenant_phone_login_id
from app.utils.helpers import utcnow, serialize_doc
from app.models.enums import UserRole, UnitStatus, RentStatus
from bson import ObjectId
from pymongo.errors import DuplicateKeyError
from typing import List, Optional

router = APIRouter(prefix="/tenants", tags=["Tenants"])


def _tenant_filter(tenant_id: str, organization_id: str) -> dict:
    if not ObjectId.is_valid(tenant_id):
        raise HTTPException(status_code=404, detail="Tenant not found")
    return {"_id": ObjectId(tenant_id), "organization_id": organization_id}


async def _get_tenant(db, tenant_filter: dict) -> dict:
    tenant = await db.tenants.find_one(tenant_filter)
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")
    return tenant


def _portal_account_filter(tenant: dict) -> Optional[dict]:
    user_id = tenant.get("user_id")
    if not ObjectId.is_valid(user_id):
        return None
    return {
        "_id": ObjectId(user_id),
        "organization_id": tenant["organization_id"],
        "role": UserRole.TENANT,
    }


def _temporary_credentials(password: Optional[str]) -> dict:
    error = password_policy_error(password or "")
    if error:
        raise HTTPException(status_code=422, detail=error)
    return {
        "hashed_password": hash_password(password),
        "must_change_password": True,
        "password_version": secrets.token_hex(16),
        "updated_at": utcnow(),
    }


async def _create_portal_account(db, tenant: dict, credentials: dict) -> dict:
    login_id = tenant.get("email") or tenant_phone_login_id(tenant["phone"])
    if await db.users.find_one({"email": login_id}, {"_id": 1}):
        raise HTTPException(status_code=409, detail="That sign-in ID is already in use")

    user = {
        "_id": ObjectId(),
        "email": login_id,
        "phone": tenant["phone"],
        "full_name": tenant["full_name"],
        "role": UserRole.TENANT,
        "organization_id": tenant["organization_id"],
        "is_active": True,
        "created_at": utcnow(),
        **credentials,
    }
    try:
        await db.users.insert_one(user)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="That sign-in ID is already in use") from None
    return user


@router.get("", response_model=dict)
async def list_tenants(
    property_id: Optional[str] = None,
    unassigned: Optional[bool] = None,
    search: Optional[str] = None,
    page: int = 1,
    per_page: int = 20,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]
    query = {"organization_id": org_id}
    if search:
        query["$or"] = [
            {"full_name": {"$regex": search, "$options": "i"}},
            {"phone": {"$regex": search, "$options": "i"}},
            {"email": {"$regex": search, "$options": "i"}},
        ]

    total = await db.tenants.count_documents(query)
    cursor = db.tenants.find(query).sort("created_at", -1).skip((page - 1) * per_page).limit(per_page)
    tenants_raw = await cursor.to_list(None)

    result = []
    for t in tenants_raw:
        t_data = serialize_doc(t)
        t_data.pop("portal_link_key", None)
        t_id = str(t_data.pop("_id", t_data.get("id")))
        t_data["id"] = t_id

        # Get active assignment
        assignment = await db.tenant_assignments.find_one({
            "organization_id": org_id,
            "tenant_id": t_id,
            "is_active": True
        })

        if unassigned and assignment:
            continue

        if assignment:
            unit = await db.units.find_one({"_id": ObjectId(assignment["unit_id"])})
            prop = await db.properties.find_one({"_id": ObjectId(assignment["property_id"])})
            t_data["unit_id"] = assignment["unit_id"]
            t_data["unit_number"] = unit.get("unit_number") if unit else None
            t_data["unit_type"] = unit.get("unit_type") if unit else None
            t_data["property_id"] = assignment["property_id"]
            t_data["property_name"] = prop.get("name") if prop else None
            t_data["monthly_rent"] = assignment.get("monthly_rent")
            t_data["rent_due_day"] = assignment.get("rent_due_day")
            t_data["joining_date"] = assignment.get("joining_date")

            # Current rent status
            from datetime import datetime, timezone
            billing_month = datetime.now(timezone.utc).strftime("%Y-%m")
            inv = await db.rent_invoices.find_one({
                "organization_id": org_id,
                "tenant_id": t_id,
                "billing_month": billing_month
            })
            t_data["current_rent_status"] = inv.get("status") if inv else "pending"

        result.append(t_data)

    return {"success": True, "data": result, "total": len(result), "page": page, "per_page": per_page}


@router.post("", response_model=dict, status_code=status.HTTP_201_CREATED)
async def create_tenant(
    data: TenantCreate,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]

    # Check phone duplicate within this organization
    existing = await db.tenants.find_one({"organization_id": org_id, "phone": data.phone.strip()})
    if existing:
        raise HTTPException(status_code=400, detail="Tenant with this phone number already exists in your organization")

    tenant_doc = {
        "full_name": data.full_name,
        "phone": data.phone.strip(),
        "email": data.email.lower().strip() if data.email else None,
        "permanent_address": data.permanent_address,
        "emergency_contact_name": data.emergency_contact_name,
        "emergency_contact_phone": data.emergency_contact_phone,
        "id_type": data.id_type,
        "id_number": data.id_number,
        "occupation": data.occupation,
        "notes": data.notes,
        "profile_photo": None,
        "owner_id": current_owner["id"],
        "organization_id": org_id,
        "has_portal_access": data.create_portal_access,
        "user_id": None,
        "created_at": utcnow(),
        "updated_at": utcnow(),
    }
    portal_user = None
    if data.create_portal_access:
        portal_user = await _create_portal_account(db, tenant_doc, _temporary_credentials(data.portal_password))
        tenant_doc["user_id"] = str(portal_user["_id"])
        tenant_doc["portal_link_key"] = secrets.token_urlsafe(24)

    try:
        result = await db.tenants.insert_one(tenant_doc)
    except Exception:
        if portal_user:
            await db.users.delete_one({"_id": portal_user["_id"]})
        raise

    return {
        "success": True,
        "message": "Tenant created successfully",
        "data": {
            "id": str(result.inserted_id),
            "portal_login_id": portal_user["email"] if portal_user else None,
            "portal_link_key": tenant_doc.get("portal_link_key"),
        },
    }


@router.get("/{tenant_id}", response_model=dict)
async def get_tenant(
    tenant_id: str,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]
    tenant = await _get_tenant(db, _tenant_filter(tenant_id, org_id))

    data = serialize_doc(tenant)
    data["id"] = str(data.pop("_id", data.get("id")))
    account_filter = _portal_account_filter(tenant)
    account = await db.users.find_one(account_filter, {"email": 1}) if account_filter else None
    data["portal_login_id"] = account["email"] if account else None
    data["has_portal_access"] = account is not None

    # Assignment
    assignment = await db.tenant_assignments.find_one({"organization_id": org_id, "tenant_id": tenant_id, "is_active": True})
    if assignment:
        unit = await db.units.find_one({"_id": ObjectId(assignment["unit_id"])})
        prop = await db.properties.find_one({"_id": ObjectId(assignment["property_id"])})
        data["unit_id"] = assignment["unit_id"]
        data["unit_number"] = unit.get("unit_number") if unit else None
        data["property_id"] = assignment["property_id"]
        data["property_name"] = prop.get("name") if prop else None
        data["monthly_rent"] = assignment.get("monthly_rent")
        data["rent_due_day"] = assignment.get("rent_due_day")
        data["joining_date"] = assignment.get("joining_date")

    return {"success": True, "data": data}


@router.put("/{tenant_id}", response_model=dict)
async def update_tenant(
    tenant_id: str,
    data: TenantUpdate,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]
    tenant_filter = _tenant_filter(tenant_id, org_id)
    tenant = await _get_tenant(db, tenant_filter)
    changes = data.model_dump(exclude_unset=True, exclude={"monthly_rent"})
    if changes.get("email"):
        changes["email"] = changes["email"].strip().lower()

    if "phone" in changes and changes["phone"] != tenant["phone"]:
        duplicate = await db.tenants.find_one({
            "_id": {"$ne": tenant["_id"]}, "organization_id": org_id, "phone": changes["phone"],
        })
        if duplicate:
            raise HTTPException(status_code=409, detail="Another tenant already uses this phone number")

    if changes:
        updated_at = utcnow()
        await db.tenants.update_one(tenant_filter, {"$set": {**changes, "updated_at": updated_at}})
        account_updates = {key: changes[key] for key in ("full_name", "phone") if key in changes}
        account_filter = _portal_account_filter(tenant)
        if account_filter and account_updates:
            await db.users.update_one(account_filter, {"$set": {**account_updates, "updated_at": updated_at}})

    if data.monthly_rent is not None:
        await db.tenant_assignments.update_many(
            {"organization_id": org_id, "tenant_id": tenant_id, "is_active": True},
            {"$set": {"monthly_rent": data.monthly_rent}},
        )

    return {"success": True, "message": "Tenant updated successfully"}


async def _get_or_create_portal_link(db, tenant_filter: dict) -> str:
    await db.tenants.update_one(
        {**tenant_filter, "portal_link_key": None},
        {"$set": {"portal_link_key": secrets.token_urlsafe(24)}},
    )
    tenant = await db.tenants.find_one(tenant_filter, {"portal_link_key": 1})
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")
    return tenant["portal_link_key"]


@router.post("/{tenant_id}/portal-link", response_model=dict)
async def create_tenant_portal_link(
    tenant_id: str,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    tenant_filter = _tenant_filter(tenant_id, current_owner["organization_id"])
    tenant = await _get_tenant(db, tenant_filter)
    account_filter = _portal_account_filter(tenant)
    if not account_filter or not await db.users.find_one(account_filter, {"_id": 1}):
        raise HTTPException(status_code=409, detail="Set up the tenant login first")
    return {"success": True, "data": {"portal_link_key": await _get_or_create_portal_link(db, tenant_filter)}}


@router.put("/{tenant_id}/portal-access", response_model=dict)
async def set_tenant_portal_access(
    tenant_id: str,
    data: TenantPortalAccess,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    tenant_filter = _tenant_filter(tenant_id, current_owner["organization_id"])
    tenant = await _get_tenant(db, tenant_filter)
    credentials = _temporary_credentials(data.temporary_password)
    account_filter = _portal_account_filter(tenant)
    user = await db.users.find_one(account_filter, {"email": 1}) if account_filter else None

    if user:
        result = await db.users.update_one(
            account_filter,
            {"$set": {**credentials, "is_active": True}, "$unset": {"refresh_token": ""}},
        )
        if not result.matched_count:
            raise HTTPException(status_code=409, detail="The portal account changed. Please try again.")
    else:
        user = await _create_portal_account(db, tenant, credentials)
        result = await db.tenants.update_one(
            {**tenant_filter, "user_id": tenant.get("user_id")},
            {"$set": {"user_id": str(user["_id"]), "has_portal_access": True, "updated_at": utcnow()}},
        )
        if not result.matched_count:
            await db.users.delete_one({"_id": user["_id"]})
            raise HTTPException(status_code=409, detail="The tenant record changed. Please try again.")

    link_key = await _get_or_create_portal_link(db, tenant_filter)
    return {"success": True, "data": {"portal_login_id": user["email"], "portal_link_key": link_key}}


@router.post("/assign", response_model=dict)
async def assign_tenant(
    data: TenantAssignmentCreate,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]

    try:
        tenant = await db.tenants.find_one({"_id": ObjectId(data.tenant_id), "organization_id": org_id})
        unit = await db.units.find_one({"_id": ObjectId(data.unit_id), "organization_id": org_id})
        prop = await db.properties.find_one({"_id": ObjectId(data.property_id), "organization_id": org_id})
    except Exception:
        raise HTTPException(status_code=404, detail="Invalid tenant, unit, or property ID")

    if not tenant or not unit or not prop:
        raise HTTPException(status_code=404, detail="Tenant, unit, or property not found in your organization")

    # Check if unit is already occupied
    if unit.get("status") == "occupied":
        raise HTTPException(status_code=400, detail="Unit is already occupied")

    # Deactivate existing active assignment for this tenant if any
    await db.tenant_assignments.update_many(
        {"organization_id": org_id, "tenant_id": data.tenant_id, "is_active": True},
        {"$set": {"is_active": False, "vacated_date": data.joining_date}}
    )

    assignment_doc = {
        **data.model_dump(),
        "organization_id": org_id,
        "is_active": True,
        "created_at": utcnow(),
    }
    await db.tenant_assignments.insert_one(assignment_doc)

    # Mark unit as occupied
    await db.units.update_one(
        {"_id": ObjectId(data.unit_id), "organization_id": org_id},
        {"$set": {"status": "occupied", "updated_at": utcnow()}}
    )

    return {"success": True, "message": "Tenant assigned to unit successfully"}


@router.post("/{tenant_id}/vacate", response_model=dict)
async def vacate_tenant(
    tenant_id: str,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]
    try:
        tenant = await db.tenants.find_one({"_id": ObjectId(tenant_id), "organization_id": org_id})
    except Exception:
        raise HTTPException(status_code=404, detail="Tenant not found")

    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")

    assignment = await db.tenant_assignments.find_one({
        "organization_id": org_id,
        "tenant_id": tenant_id,
        "is_active": True
    })
    if not assignment:
        raise HTTPException(status_code=400, detail="Tenant has no active unit assignment")

    # Deactivate assignment
    await db.tenant_assignments.update_one(
        {"_id": assignment["_id"]},
        {"$set": {"is_active": False, "vacated_date": utcnow().strftime("%Y-%m-%d")}}
    )

    # Mark unit as vacant
    await db.units.update_one(
        {"_id": ObjectId(assignment["unit_id"]), "organization_id": org_id},
        {"$set": {"status": "vacant", "updated_at": utcnow()}}
    )

    return {"success": True, "message": "Tenant vacated successfully"}
