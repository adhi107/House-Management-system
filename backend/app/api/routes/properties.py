from fastapi import APIRouter, Depends, HTTPException, Query, status
from app.schemas.property import PropertyCreate, PropertyUpdate, PropertyResponse, PropertyDetailResponse
from app.schemas.base import BaseResponse
from app.database.connection import get_db
from app.api.dependencies.auth import require_owner
from app.services.inventory_plan import inventory_records
from app.services.unit_occupancy import unit_inventory, unit_views
from app.utils.helpers import utcnow, serialize_doc
from bson import ObjectId
from typing import List, Optional

router = APIRouter(prefix="/properties", tags=["Properties"])


@router.get("", response_model=dict)
async def list_properties(
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]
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
        result.append(data)

    return {"success": True, "data": result, "total": len(result)}


@router.post("", response_model=dict, status_code=status.HTTP_201_CREATED)
async def create_property(
    data: PropertyCreate,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]

    prop_id = ObjectId()
    now = utcnow()
    scope = {"organization_id": org_id, "property_id": str(prop_id)}
    prop_doc = {
        "_id": prop_id,
        **data.model_dump(exclude={"inventory"}),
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
        "data": {"id": str(prop_id), "inventory_count": len(units)},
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

    data = serialize_doc(prop)
    data["id"] = prop_id
    data.pop("_id", None)
    data["total_units"] = total_units
    data["occupied_units"] = occupied
    data["vacant_units"] = vacant
    data["monthly_rent"] = monthly_rent
    data["occupancy_rate"] = round((occupied / total_units * 100) if total_units else 0, 1)
    data["floors"] = list(floors_map.values())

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

    updates = {
        k: v for k, v in data.model_dump(exclude_unset=True).items()
        if v is not None or k in ("logo_image", "booking_contact_phone")
    }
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
