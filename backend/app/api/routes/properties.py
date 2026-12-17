from fastapi import APIRouter, Depends, HTTPException, Query, status
from app.schemas.property import PropertyCreate, PropertyUpdate, PropertyResponse, PropertyDetailResponse
from app.schemas.base import BaseResponse
from app.database.connection import get_db
from app.api.dependencies.auth import require_owner
from app.services.inventory_plan import inventory_records
from app.services.unit_occupancy import unit_inventory, unit_views
from app.services.whatsapp_events import property_whatsapp_state
from app.utils.helpers import utcnow, serialize_doc
from bson import ObjectId
from typing import List, Optional

router = APIRouter(prefix="/properties", tags=["Properties"])


async def _org_whatsapp_doc(db, org_id: str) -> dict | None:
    if not ObjectId.is_valid(org_id):
        return None
    return await db.organizations.find_one(
        {"_id": ObjectId(org_id)},
        {"settings.feature_whatsapp": 1},
    )


def _apply_property_whatsapp_fields(data: dict, org: dict | None, prop: dict) -> dict:
    wa = property_whatsapp_state(org, prop)
    data["whatsapp_enabled"] = wa["effective_enabled"]
    data["whatsapp_preference"] = wa["preference"]
    data["org_whatsapp_enabled"] = wa["org_enabled"]
    data["whatsapp_legacy_ambiguous"] = wa["legacy_ambiguous"]
    return data


@router.get("", response_model=dict)
async def list_properties(
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]
    org = await _org_whatsapp_doc(db, org_id)
    org_enabled = bool((org or {}).get("settings", {}).get("feature_whatsapp") is True)
    cursor = db.properties.find({"organization_id": org_id}).sort("created_at", -1)
    properties_raw = await cursor.to_list(None)

    result = []
    for p in properties_raw:
        prop_id = str(p["_id"])
        inventory = await unit_inventory(db, {"organization_id": org_id, "property_id": prop_id})
        total_units = inventory["total_units"]
        occupied_units = inventory["occupied_units"]

        data = serialize_doc(p)
        data["id"] = prop_id
        data.pop("_id", None)
        data.update(inventory)
        data["occupancy_rate"] = round((occupied_units / total_units * 100) if total_units else 0, 1)
        _apply_property_whatsapp_fields(data, org, p)
        result.append(data)

    return {"success": True, "data": result, "total": len(result), "org_whatsapp_enabled": org_enabled}


@router.post("", response_model=dict, status_code=status.HTTP_201_CREATED)
async def create_property(
    data: PropertyCreate,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]
    org = await _org_whatsapp_doc(db, org_id)
    org_enabled = bool((org or {}).get("settings", {}).get("feature_whatsapp") is True)
    if data.whatsapp_enabled is True and not org_enabled:
        raise HTTPException(422, "Cannot enable WhatsApp alerts on a property when organization WhatsApp Alerts are disabled")

    if data.whatsapp_preference == "disabled" or (data.whatsapp_preference is None and data.whatsapp_enabled is False):
        preference = "disabled"
        effective_wa = False
    else:
        preference = "inherit"
        effective_wa = org_enabled

    prop_id = ObjectId()
    now = utcnow()
    scope = {"organization_id": org_id, "property_id": str(prop_id)}
    prop_doc = {
        "_id": prop_id,
        **data.model_dump(exclude={"inventory", "whatsapp_enabled", "whatsapp_preference"}),
        "whatsapp_preference": preference,
        "whatsapp_enabled": effective_wa,
        "organization_id": org_id,
        "owner_id": current_owner["id"],
        "created_at": now,
        "updated_at": now,
    }
    units = [unit for layout in data.inventory for unit in inventory_records(layout, scope, now)]
    if units:
        try:
            await db.units.insert_many(units, ordered=True)
        except Exception:
            await db.units.delete_many(scope)
            raise
    try:
        await db.properties.insert_one(prop_doc)
    except Exception:
        # If the database accepted the insert but lost its response, retain the published inventory.
        if not await db.properties.find_one({"_id": prop_id}, {"_id": 1}):
            if units:
                await db.units.delete_many(scope)
            raise

    return {
        "success": True,
        "message": "Property created successfully",
        "data": {
            "id": str(prop_id),
            "inventory_count": len(units),
            "whatsapp_preference": preference,
            "whatsapp_enabled": effective_wa,
        },
    }


@router.get("/{property_id}", response_model=dict)
async def get_property(
    property_id: str,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]
    try:
        prop = await db.properties.find_one({"_id": ObjectId(property_id), "organization_id": org_id})
    except Exception:
        raise HTTPException(status_code=404, detail="Property not found")

    if not prop:
        raise HTTPException(status_code=404, detail="Property not found")

    prop_id = str(prop["_id"])
    units_raw = await db.units.find({"organization_id": org_id, "property_id": prop_id}).to_list(None)
    units = await unit_views(db, org_id, units_raw)

    floors_map = {}
    for u in units:
        f_num = u.get("floor_number", 1)
        if f_num not in floors_map:
            floors_map[f_num] = {"floor_number": f_num, "total": 0, "occupied": 0, "units": []}

        floors_map[f_num]["units"].append(u)
        floors_map[f_num]["total"] += 1
        if u.get("status") == "occupied":
            floors_map[f_num]["occupied"] += 1

    total_units = len(units)
    occupied = sum(1 for u in units if u.get("status") == "occupied")
    vacant = sum(1 for u in units if u.get("status") == "vacant")
    monthly_rent = sum(u.get("monthly_rent", 0) for u in units if u.get("status") == "occupied")

    org = await _org_whatsapp_doc(db, org_id)
    data = serialize_doc(prop)
    data["id"] = prop_id
    data.pop("_id", None)
    data["total_units"] = total_units
    data["occupied_units"] = occupied
    data["vacant_units"] = vacant
    data["monthly_rent"] = monthly_rent
    data["occupancy_rate"] = round((occupied / total_units * 100) if total_units else 0, 1)
    data["floors"] = list(floors_map.values())
    _apply_property_whatsapp_fields(data, org, prop)

    return {"success": True, "data": data}


@router.put("/{property_id}", response_model=dict)
async def update_property(
    property_id: str,
    data: PropertyUpdate,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]
    try:
        prop = await db.properties.find_one({"_id": ObjectId(property_id), "organization_id": org_id})
    except Exception:
        raise HTTPException(status_code=404, detail="Property not found")

    if not prop:
        raise HTTPException(status_code=404, detail="Property not found")

    org = await _org_whatsapp_doc(db, org_id)
    org_enabled = bool((org or {}).get("settings", {}).get("feature_whatsapp") is True)
    if data.whatsapp_enabled is True and not org_enabled:
        raise HTTPException(422, "Cannot enable WhatsApp alerts on a property when organization WhatsApp Alerts are disabled")

    updates = {
        k: v for k, v in data.model_dump(exclude_unset=True).items()
        if v is not None or k in ("logo_image", "booking_contact_phone")
    }
    if "whatsapp_preference" in updates or "whatsapp_enabled" in updates:
        req_pref = updates.get("whatsapp_preference")
        req_enabled = updates.get("whatsapp_enabled")
        if req_pref == "disabled" or (req_pref is None and req_enabled is False):
            updates["whatsapp_preference"] = "disabled"
            updates["whatsapp_enabled"] = False
        else:
            updates["whatsapp_preference"] = "inherit"
            updates["whatsapp_enabled"] = org_enabled
    updates["updated_at"] = utcnow()

    await db.properties.update_one(
        {"_id": ObjectId(property_id), "organization_id": org_id},
        {"$set": updates}
    )
    return {"success": True, "message": "Property updated successfully"}


@router.delete("/{property_id}", response_model=dict)
async def delete_property(
    property_id: str,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]
    try:
        prop = await db.properties.find_one({"_id": ObjectId(property_id), "organization_id": org_id})
    except Exception:
        raise HTTPException(status_code=404, detail="Property not found")

    if not prop:
        raise HTTPException(status_code=404, detail="Property not found")

    # Check for active units
    inventory = await unit_inventory(db, {"organization_id": org_id, "property_id": property_id})
    if inventory["occupied_units"] > 0:
        raise HTTPException(status_code=400, detail="Cannot delete property with occupied units")

    if await db.units.find_one({"organization_id": org_id, "property_id": property_id, "$or": [
        {"booking_hold.expires_at": {"$gt": utcnow()}}, {"transfer_hold": {"$ne": None}}, {"room_transfer_release": {"$ne": None}},
    ]}, {"_id": 1}):
        raise HTTPException(409, "Release room bookings or transfers before deleting this building")

    await db.properties.delete_one({"_id": ObjectId(property_id), "organization_id": org_id})
    await db.units.delete_many({"organization_id": org_id, "property_id": property_id})
    return {"success": True, "message": "Property deleted successfully"}
