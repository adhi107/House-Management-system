from app.services.whatsapp_events import PENDING, append_intents, intent
import re
import secrets
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from app.schemas.tenant import (
    TenantCreate, TenantUpdate, TenantResponse,
    TenantAssignmentCreate, TenantPortalAccess, TenantRoomTransfer, TenantVacate
)
from app.schemas.base import BaseResponse
from app.database.connection import get_db
from app.api.dependencies.auth import require_owner
from app.core.security import hash_password, password_policy_error, tenant_phone_login_id
from app.utils.helpers import utcnow, serialize_doc
from app.models.enums import UserRole, UnitStatus, RentStatus
from app.services.booking_holds import active_hold, unheld_filter
from app.services.unit_occupancy import occupancy_today
from app.services.room_transfers import (
    NO_OPEN_TRANSFER, OPEN_TRANSFER_STATES, cancel_transfer, pending_transfer_view, schedule_transfer, unit_charges,
)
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

    booking = None
    phone = data.phone.strip()
    existing_filter = {"organization_id": org_id, "phone": phone}
    if data.booking_id:
        booking, booked_unit = await _confirmed_booking(db, org_id, data.booking_id, phone)
        digits = re.sub(r"[^0-9]", "", phone)
        existing_filter["phone"] = {"$regex": r"^\D*" + r"\D*".join(digits) + r"\D*$"}
    existing = await db.tenants.find_one(existing_filter)
    if existing and not booking:
        raise HTTPException(status_code=400, detail="Tenant with this phone number already exists in your organization")

    tenant_doc = {
        "_id": ObjectId(),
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
    if existing:
        tenant_doc = existing

    selected = data.assignment
    assignment_data = None
    if booking and selected and (selected.unit_id != booking["unit_id"] or selected.property_id != booking["property_id"]):
        raise HTTPException(409, "This booking is for a different room or bed")
    if booking and selected:
        has_assignment = existing and await db.tenant_assignments.find_one({
            "organization_id": org_id, "tenant_id": str(existing["_id"]), "is_active": True,
        }, {"_id": 1})
        if has_assignment or await _unit_is_occupied(db, org_id, booked_unit):
            selected = None

    if selected:
        unit = await _get_assignment_unit(db, org_id, selected.property_id, selected.unit_id)
        charges = unit_charges(unit)
        if selected.expected_charges and selected.expected_charges.model_dump() != charges:
            raise HTTPException(409, "This room's charges changed. Refresh the room list and review the new amounts.")
        assignment_data = TenantAssignmentCreate(
            tenant_id=str(tenant_doc["_id"]), unit_id=str(unit["_id"]),
            property_id=unit["property_id"], joining_date=selected.joining_date.isoformat(),
            rent_due_day=selected.rent_due_day, **charges,
        )

    booking_claim = None
    if booking:
        booking_claim = {"_id": booking["_id"], "organization_id": org_id,
                         "onboarded_tenant_id": str(tenant_doc["_id"])}
        claim = await db.room_bookings.update_one(
            {**booking_claim, "status": "confirmed", "onboarded_tenant_id": None},
            {"$set": {"onboarded_tenant_id": str(tenant_doc["_id"]),
                      "whatsapp_assignment_deferred": assignment_data is None}},
        )
        if not claim.matched_count:
            raise HTTPException(409, "This booking already has a tenant profile. Open it from Room bookings.")

    portal_user = None
    portal_notice = None
    restored_portal = None
    assignment = assigned_booking = None
    try:
        if data.create_portal_access and not tenant_doc.get("user_id"):
            portal_user = await _create_portal_account(db, tenant_doc, _temporary_credentials(data.portal_password))
            portal_fields = {
                "user_id": str(portal_user["_id"]), "has_portal_access": True,
                "portal_link_key": tenant_doc.get("portal_link_key") or secrets.token_urlsafe(24),
            }
            if not assignment_data:
                scope = {name: booking[name] for name in ("property_id", "unit_id")} if booking else {}
                if booking:
                    scope["booking_id"] = str(booking["_id"])
                portal_notice = intent(
                    "portal.access_ready", "ready", version=str(portal_user["_id"]),
                    recipient_id=str(tenant_doc["_id"]), **scope,
                )
            if existing:
                restored_portal = {key: existing.get(key) for key in portal_fields}
                changed = await db.tenants.update_one(
                    {"_id": existing["_id"], "organization_id": org_id, "user_id": existing.get("user_id")},
                    {"$set": portal_fields, **(append_intents(portal_notice) if portal_notice else {})},
                )
                if not changed.matched_count:
                    raise HTTPException(409, "The tenant’s login changed. Refresh the booking to continue.")
            tenant_doc = {**tenant_doc, **portal_fields}
        if not existing:
            if portal_notice:
                tenant_doc[PENDING] = [portal_notice]
            await db.tenants.insert_one(tenant_doc)
        if assignment_data:
            assignment, assigned_booking = await _create_assignment(
                db, org_id, tenant_doc, unit, assignment_data, data.booking_id or selected.booking_id,
                portal_account_id=str(portal_user["_id"]) if portal_user else None,
            )
    except Exception:
        if not existing:
            await db.tenants.delete_one({"_id": tenant_doc["_id"]})
        if portal_user:
            if existing and restored_portal:
                rollback = {"$set": restored_portal}
                if portal_notice:
                    rollback["$pull"] = {PENDING: portal_notice}
                await db.tenants.update_one(
                    {"_id": existing["_id"], "user_id": str(portal_user["_id"])}, rollback,
                )
            await db.users.delete_one({"_id": portal_user["_id"]})
        if booking_claim:
            await db.room_bookings.update_one(booking_claim, {"$unset": {"onboarded_tenant_id": "", "whatsapp_assignment_deferred": ""}})
        raise
    if assignment:
        await _complete_booking(db, assignment, assigned_booking)

    return {
        "success": True,
        "message": "Tenant created successfully",
        "data": {
            "id": str(tenant_doc["_id"]),
            "unit_id": assignment["unit_id"] if assignment else None,
            "booking_deferred": bool(booking and not assignment),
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
        data["tenant_assignment_id"] = str(assignment["_id"])
        data["room_number"] = (unit or {}).get("room_number")
        data["bed_number"] = (unit or {}).get("bed_number")
        data["property_id"] = assignment["property_id"]
        data["property_name"] = prop.get("name") if prop else None
        data["monthly_rent"] = assignment.get("monthly_rent")
        data["rent_due_day"] = assignment.get("rent_due_day")
        data["joining_date"] = assignment.get("joining_date")

    pending = await db.tenant_assignments.find_one({
        "organization_id": org_id, "tenant_id": tenant_id,
        "room_transfer.state": {"$in": list(OPEN_TRANSFER_STATES)},
    }, {"room_transfer": 1})
    data["pending_room_transfer"] = pending_transfer_view(pending) if pending else None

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
        assignment = await db.tenant_assignments.find_one({
            "organization_id": tenant["organization_id"], "tenant_id": tenant_id, "is_active": True,
        }) or {}
        result = await db.tenants.update_one(
            {**tenant_filter, "user_id": tenant.get("user_id")},
            {"$set": {"user_id": str(user["_id"]), "has_portal_access": True, "updated_at": utcnow()},
             **append_intents(intent(
                 "portal.access_ready", "ready", version=str(user["_id"]), recipient_id=tenant_id,
                 property_id=assignment.get("property_id"), unit_id=assignment.get("unit_id"),
             ))},
        )
        if not result.matched_count:
            await db.users.delete_one({"_id": user["_id"]})
            raise HTTPException(status_code=409, detail="The tenant record changed. Please try again.")

    link_key = await _get_or_create_portal_link(db, tenant_filter)
    return {"success": True, "data": {"portal_login_id": user["email"], "portal_link_key": link_key}}


async def _get_assignment_unit(db, org_id: str, property_id: str, unit_id: str) -> dict:
    if not all(ObjectId.is_valid(value) for value in (property_id, unit_id)):
        raise HTTPException(404, "Building or room not found")
    scope = {"organization_id": org_id}
    unit = await db.units.find_one({"_id": ObjectId(unit_id), **scope})
    if not unit or not await db.properties.find_one({"_id": ObjectId(property_id), **scope}, {"_id": 1}):
        raise HTTPException(404, "Building or room not found in your organization")
    if unit.get("property_id") != property_id:
        raise HTTPException(400, "This room belongs to a different building")
    return unit


async def _confirmed_booking(db, org_id: str, booking_id: str, phone: str):
    if not ObjectId.is_valid(booking_id):
        raise HTTPException(404, "Room booking not found")
    booking = await db.room_bookings.find_one({"_id": ObjectId(booking_id), "organization_id": org_id})
    if not booking:
        raise HTTPException(404, "Room booking not found")
    if booking.get("status") != "confirmed":
        raise HTTPException(409, "Accept the booking before onboarding the applicant.")
    if re.sub(r"[^0-9]", "", phone) != booking.get("phone"):
        raise HTTPException(409, "Use the mobile number on the accepted booking.")
    unit = await _get_assignment_unit(db, org_id, booking["property_id"], booking["unit_id"])
    hold = active_hold(unit, utcnow())
    if not hold or hold["id"] != booking_id or unit.get("transfer_hold"):
        raise HTTPException(409, "The booking hold changed or expired. Open Room bookings to review it.")
    return booking, unit


async def _unit_is_occupied(db, org_id, unit) -> bool:
    if unit.get("status") not in (None, UnitStatus.VACANT):
        return True
    return bool(await db.tenant_assignments.find_one(
        {"organization_id": org_id, "unit_id": str(unit["_id"]), "is_active": True}, {"_id": 1},
    ))


async def _create_assignment(db, org_id, tenant, unit, data: TenantAssignmentCreate, booking_id=None, portal_account_id=None):
    if await _unit_is_occupied(db, org_id, unit):
        raise HTTPException(409, "This room is no longer vacant")

    now = utcnow()
    hold = active_hold(unit, now)
    booking = None
    hold_filter = unheld_filter(now)
    if booking_id and (not hold or hold["id"] != booking_id):
        raise HTTPException(409, "The booking hold changed or expired. Review the request before assigning.")
    if hold:
        booking = await db.room_bookings.find_one({
            "_id": ObjectId(hold["id"]), "organization_id": org_id, "unit_id": data.unit_id,
            "status": {"$in": ["pending", "confirmed"]},
        })
        phone = re.sub(r"[^0-9]", "", tenant.get("phone") or "")
        if not booking or phone != booking["phone"]:
            raise HTTPException(409, "This room is held for a booking applicant. Review or release the hold first.")
        if booking.get("onboarded_tenant_id") not in (None, str(tenant["_id"])):
            raise HTTPException(409, "Use the tenant profile linked to this booking.")
        try:
            joining_date = date.fromisoformat(data.joining_date).isoformat()
        except ValueError:
            raise HTTPException(422, "Enter a valid move-in date") from None
        if joining_date < booking["move_in_date"]:
            raise HTTPException(422, "Use the requested move-in date or a later date")
        hold_filter = {"booking_hold.id": hold["id"], "booking_hold.expires_at": {"$gt": now},
                       "transfer_hold": None, "room_transfer_release": None}

    unit_key = {"_id": unit["_id"], "organization_id": org_id}
    reserved = await db.units.update_one(
        {**unit_key, "status": unit.get("status"), "updated_at": unit.get("updated_at"),
         "monthly_rent": unit.get("monthly_rent"), "maintenance_charge": unit.get("maintenance_charge"),
         "security_deposit": unit.get("security_deposit"), **hold_filter},
        {"$set": {"status": UnitStatus.OCCUPIED, "updated_at": now}},
    )
    if not reserved.modified_count:
        raise HTTPException(409, "The room's availability changed. Refresh and try again.")

    assignment_id = ObjectId()
    assignment_doc = {
        "_id": assignment_id,
        **data.model_dump(),
        "organization_id": org_id,
        "is_active": True,
        "created_at": now,
    }
    if portal_account_id:
        assignment_doc[PENDING] = [intent(
            "portal.access_ready", "ready", version=portal_account_id, recipient_id=data.tenant_id,
            booking_id=str(booking["_id"]) if booking else None,
        )]
    else:
        assignment_doc[PENDING] = [intent(
            "occupancy.updated", "assigned", version="assigned", recipient_id=data.tenant_id,
            booking_id=str(booking["_id"]) if booking else None,
        )]
    try:
        await db.tenant_assignments.insert_one(assignment_doc)
    except Exception:
        if not await db.tenant_assignments.find_one({"_id": assignment_id}):
            await db.units.update_one(
                {**unit_key, "status": UnitStatus.OCCUPIED, "updated_at": now},
                {"$set": {"status": unit.get("status")}},
            )
            raise
    return assignment_doc, booking


async def _complete_booking(db, assignment, booking):
    if booking:
        await db.room_bookings.update_one({"_id": booking["_id"]}, {"$set": {
            "status": "assigned", "onboarded_tenant_id": assignment["tenant_id"],
        }})
        await db.units.update_one(
            {"_id": ObjectId(assignment["unit_id"]), "organization_id": assignment["organization_id"],
             "booking_hold.id": str(booking["_id"])},
            {"$unset": {"booking_hold": ""}},
        )


@router.post("/{tenant_id}/assign-booking/{booking_id}")
async def assign_onboarded_booking(tenant_id: str, booking_id: str, current_owner=Depends(require_owner), db=Depends(get_db)):
    org_id = current_owner["organization_id"]
    tenant = await _get_tenant(db, _tenant_filter(tenant_id, org_id))
    booking, unit = await _confirmed_booking(db, org_id, booking_id, tenant["phone"])
    if booking.get("onboarded_tenant_id") != str(tenant["_id"]):
        raise HTTPException(409, "This booking is linked to a different tenant profile.")
    if await db.tenant_assignments.find_one({
        "organization_id": org_id, "tenant_id": tenant_id, "$or": [
            {"is_active": True}, {"room_transfer.state": {"$in": list(OPEN_TRANSFER_STATES)}},
        ],
    }, {"_id": 1}):
        raise HTTPException(409, "This tenant already has a room or a scheduled transfer. Review their current assignment first.")
    if await _unit_is_occupied(db, org_id, unit):
        raise HTTPException(409, "The booked room is still occupied. Record the move-out before assigning this tenant.")
    charges = unit_charges(unit)
    if any(value != booking.get(key) for key, value in charges.items()):
        raise HTTPException(409, "The room charges changed since the booking. Review the booking before assigning.")
    data = TenantAssignmentCreate(
        tenant_id=tenant_id, unit_id=booking["unit_id"], property_id=booking["property_id"],
        joining_date=max(occupancy_today().isoformat(), booking["move_in_date"]), **charges,
    )
    assignment, assigned_booking = await _create_assignment(db, org_id, tenant, unit, data, booking_id)
    await _complete_booking(db, assignment, assigned_booking)
    return {"success": True, "data": {"tenant_id": tenant_id, "unit_id": assignment["unit_id"]}}


@router.post("/assign", response_model=dict)
async def assign_tenant(
    data: TenantAssignmentCreate,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]
    tenant = await _get_tenant(db, _tenant_filter(data.tenant_id, org_id))
    if await db.tenant_assignments.find_one({"organization_id": org_id, "tenant_id": data.tenant_id, "$or": [
        {"is_active": True}, {"room_transfer.state": {"$in": list(OPEN_TRANSFER_STATES)}},
    ]}, {"_id": 1}):
        raise HTTPException(409, "Open the tenant profile and use Change room for the current assignment")
    unit = await _get_assignment_unit(db, org_id, data.property_id, data.unit_id)
    assignment, booking = await _create_assignment(db, org_id, tenant, unit, data)
    await _complete_booking(db, assignment, booking)
    return {"success": True, "message": "Tenant assigned to unit successfully"}


@router.post("/{tenant_id}/room-transfer", status_code=201)
async def change_tenant_room(
    tenant_id: str, data: TenantRoomTransfer, current_owner=Depends(require_owner), db=Depends(get_db),
):
    org_id = current_owner["organization_id"]
    tenant = await _get_tenant(db, _tenant_filter(tenant_id, org_id))
    if not ObjectId.is_valid(data.source_assignment_id):
        raise HTTPException(409, "Refresh the tenant’s current assignment")
    source = await db.tenant_assignments.find_one({
        "_id": ObjectId(data.source_assignment_id), "organization_id": org_id,
        "tenant_id": str(tenant["_id"]), "is_active": True,
    })
    if not source:
        raise HTTPException(409, "The current assignment has changed. Refresh and try again")
    unit = await _get_assignment_unit(db, org_id, data.property_id, data.unit_id)
    building = await db.properties.find_one({"_id": ObjectId(unit["property_id"]), "organization_id": org_id}, {"name": 1})
    if not building:
        raise HTTPException(404, "Building not found")
    return {"success": True, "data": await schedule_transfer(db, source, unit, building, data)}


@router.delete("/{tenant_id}/room-transfer/{transfer_id}")
async def cancel_tenant_room_transfer(tenant_id: str, transfer_id: str, current_owner=Depends(require_owner), db=Depends(get_db)):
    org_id = current_owner["organization_id"]
    tenant = await _get_tenant(db, _tenant_filter(tenant_id, org_id))
    source = await db.tenant_assignments.find_one({
        "organization_id": org_id, "tenant_id": str(tenant["_id"]), "room_transfer.id": transfer_id,
    })
    if not source:
        raise HTTPException(404, "Room transfer not found")
    if source["room_transfer"]["state"] != "cancelled":
        await cancel_transfer(db, source)
    return {"success": True}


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

    # A scheduled transfer retains the current assignment until the owner cancels it.
    vacated_date = utcnow().strftime("%Y-%m-%d")
    vacated = await db.tenant_assignments.update_one(
        {"_id": assignment["_id"], "is_active": True, **NO_OPEN_TRANSFER},
        {"$set": {"is_active": False, "vacated_date": vacated_date}, **append_intents(intent(
            "occupancy.updated", "vacated", version=vacated_date, recipient_id=tenant_id, vacated_date=vacated_date,
        ))},
    )
    if not vacated.matched_count:
        raise HTTPException(409, "Cancel the scheduled transfer before vacating this tenant")


    # Mark unit as vacant
    await db.units.update_one(
        {"_id": ObjectId(assignment["unit_id"]), "organization_id": org_id},
        {"$set": {"status": "vacant", "updated_at": utcnow()}}
    )

    return {"success": True, "message": "Tenant vacated successfully"}
