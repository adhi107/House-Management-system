from app.services.whatsapp_events import append_intents, intent
from fastapi import APIRouter, Depends, HTTPException, status
from app.schemas.unit import MoveOutNoticeUpdate, UnitCreate, UnitUpdate
from app.database.connection import get_db
from app.api.dependencies.auth import require_owner
from app.models.enums import UnitStatus
from app.services.booking_holds import unheld_filter
from app.services.inventory_plan import inventory_records
from app.services.room_transfers import NO_OPEN_TRANSFER
from app.services.unit_occupancy import NEWEST_ASSIGNMENT_FIRST, unit_is_occupied, unit_views
from app.utils.helpers import utcnow
from bson import ObjectId
from pymongo.errors import BulkWriteError, DuplicateKeyError
from typing import Optional

router = APIRouter(prefix="/units", tags=["Units"])


@router.get("", response_model=dict)
async def list_units(
    property_id: Optional[str] = None,
    status: Optional[str] = None,
    floor: Optional[int] = None,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]
    query = {"organization_id": org_id}
    if property_id:
        query["property_id"] = property_id
    if status:
        query["status"] = {"$in": [status, None]} if status in (UnitStatus.OCCUPIED, UnitStatus.VACANT) else status
    if floor is not None:
        query["floor_number"] = floor

    units_cursor = db.units.find(query).sort([("floor_number", 1), ("unit_number", 1)])
    units_raw = await units_cursor.to_list(None)

    result = await unit_views(db, org_id, units_raw)
    if status:
        result = [unit for unit in result if unit.get("status") == status]

    return {"success": True, "data": result, "total": len(result)}


@router.post("", response_model=dict, status_code=status.HTTP_201_CREATED)
async def create_unit(
    data: UnitCreate,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]

    # Verify property belongs to this organization
    try:
        prop = await db.properties.find_one({"_id": ObjectId(data.property_id), "organization_id": org_id})
    except Exception:
        raise HTTPException(status_code=404, detail="Property not found")

    if not prop:
        raise HTTPException(status_code=404, detail="Property not found in your organization")

    number = data.unit_number.strip()
    if not number:
        raise HTTPException(422, "Enter a room or unit number")
    scope = {"organization_id": org_id, "property_id": str(prop["_id"])}
    count = data.sharing_capacity
    names = [f"{number}/B{i}" for i in range(1, count + 1)] if count else [number]
    if await db.units.find_one({**scope, "$or": [
        {"unit_number": {"$in": [number, *names]}},
        {"room_number": number},
    ]}, {"_id": 1}):
        raise HTTPException(409, f"Room or unit {number} already exists in this building")

    records = inventory_records(data, scope, utcnow())
    if not count:
        try:
            result = await db.units.insert_one(records[0])
        except DuplicateKeyError:
            raise HTTPException(409, f"Unit {number} already exists in this building") from None
        return {"success": True, "message": "Unit created successfully", "data": {"id": str(result.inserted_id)}}

    try:
        await db.units.insert_many(records, ordered=True)
    except BulkWriteError as exc:
        await db.units.delete_many({**scope, "room_group_id": records[0]["room_group_id"]})
        if any(err.get("code") == 11000 for err in exc.details.get("writeErrors", [])):
            raise HTTPException(409, f"Room {number} already exists in this building") from None
        raise
    ids = [str(bed["_id"]) for bed in records]
    return {
        "success": True, "message": "Room and bed spaces created successfully",
        "data": {"id": ids[0], "bed_ids": ids},
    }



@router.get("/{unit_id}", response_model=dict)
async def get_unit(
    unit_id: str,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]
    try:
        unit = await db.units.find_one({"_id": ObjectId(unit_id), "organization_id": org_id})
    except Exception:
        raise HTTPException(status_code=404, detail="Unit not found")

    if not unit:
        raise HTTPException(status_code=404, detail="Unit not found")

    [data] = await unit_views(db, org_id, [unit])
    return {"success": True, "data": data}


@router.put("/{unit_id}/move-out-notice", response_model=dict)
async def update_move_out_notice(
    unit_id: str,
    data: MoveOutNoticeUpdate,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]
    if not ObjectId.is_valid(unit_id):
        raise HTTPException(status_code=404, detail="Unit not found")
    unit = await db.units.find_one({"_id": ObjectId(unit_id), "organization_id": org_id})
    if not unit:
        raise HTTPException(status_code=404, detail="Unit not found")
    if unit.get("status") not in (None, UnitStatus.OCCUPIED):
        raise HTTPException(status_code=409, detail="Move-out notices require an occupied unit")

    active_assignment = {"organization_id": org_id, "unit_id": str(unit["_id"]), "is_active": True}
    assignment = await db.tenant_assignments.find_one(active_assignment, sort=NEWEST_ASSIGNMENT_FIRST)
    if not assignment:
        raise HTTPException(status_code=409, detail="This unit has no active tenant assignment")
    changed = "The tenant assignment has changed. Refresh the unit and try again."
    if data.tenant_assignment_id is not None and data.tenant_assignment_id != str(assignment["_id"]):
        raise HTTPException(status_code=409, detail=changed)
    if data.tenant_id is not None and data.tenant_id != assignment.get("tenant_id"):
        raise HTTPException(status_code=409, detail=changed)

    update = {"$unset": {"planned_vacate_date": ""}}
    if data.planned_vacate_date is not None:
        update = {"$set": {"planned_vacate_date": data.planned_vacate_date.isoformat()}}
    planned = data.planned_vacate_date.isoformat() if data.planned_vacate_date else None
    assignment_filter = {**active_assignment, "_id": assignment["_id"], **NO_OPEN_TRANSFER}
    result = await db.tenant_assignments.update_one(
        {**assignment_filter, "planned_vacate_date": {"$ne": planned}},
        {**update, **append_intents(intent(
            "occupancy.updated", "move_out_planned" if planned else "move_out_plan_cleared",
            recipient_id=assignment["tenant_id"], planned_vacate_date=planned,
        ))},
    )
    if not result.matched_count:
        result = await db.tenant_assignments.update_one(assignment_filter, update)
    if not result.matched_count:
        raise HTTPException(status_code=409, detail="The assignment changed or has a scheduled transfer")

    return await get_unit(unit_id, current_owner, db)


@router.put("/{unit_id}", response_model=dict)
async def update_unit(
    unit_id: str,
    data: UnitUpdate,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]
    try:
        unit = await db.units.find_one({"_id": ObjectId(unit_id), "organization_id": org_id})
    except Exception:
        raise HTTPException(status_code=404, detail="Unit not found")

    if not unit:
        raise HTTPException(status_code=404, detail="Unit not found")

    if unit.get("room_group_id") and any(
        getattr(data, field) is not None and getattr(data, field) != unit.get(field)
        for field in ("unit_number", "floor_number")
    ):
        raise HTTPException(409, "Bed numbers and floors follow their shared room")

    if unit.get("room_group_id") and data.status is not None and data.status != unit.get("status") and (
        data.status == UnitStatus.OCCUPIED or await unit_is_occupied(db, org_id, unit)
    ):
        raise HTTPException(409, "Assign or vacate the resident to change bed occupancy")

    updates = {k: v for k, v in data.model_dump().items() if v is not None}
    updates["updated_at"] = utcnow()

    unit_key = {"_id": unit["_id"], "organization_id": org_id}
    if data.status == unit.get("status"):
        updates.pop("status", None)
    if any(field in updates and updates[field] != unit.get(field) for field in ("status", "unit_number", "floor_number")):
        unit_key.update({"transfer_hold": None, "room_transfer_release": None, "status": unit.get("status")})
    saved = await db.units.update_one(unit_key, {"$set": updates})
    if not saved.matched_count:
        raise HTTPException(409, "This room is reserved for a tenant transfer")
    return {"success": True, "message": "Unit updated successfully"}


@router.delete("/{unit_id}", response_model=dict)
async def delete_unit(
    unit_id: str,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    org_id = current_owner["organization_id"]
    try:
        unit = await db.units.find_one({"_id": ObjectId(unit_id), "organization_id": org_id})
    except Exception:
        raise HTTPException(status_code=404, detail="Unit not found")

    if not unit:
        raise HTTPException(status_code=404, detail="Unit not found")

    if await unit_is_occupied(db, org_id, unit):
        raise HTTPException(status_code=400, detail="Cannot delete an occupied unit")

    result = await db.units.delete_one({"_id": unit["_id"], "organization_id": org_id, "status": unit.get("status"), **unheld_filter(utcnow())})
    if not result.deleted_count:
        raise HTTPException(409, "This room changed or is held for a booking or transfer")
    return {"success": True, "message": "Unit deleted successfully"}
