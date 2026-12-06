import asyncio
from datetime import timedelta
import logging
from math import isfinite

from bson import ObjectId
from fastapi import HTTPException
from pymongo import ReturnDocument

from app.models.enums import UnitStatus
from app.services.booking_holds import active_hold, unheld_filter
from app.services.unit_occupancy import occupancy_today
from app.utils.helpers import utcnow
from app.services.whatsapp_events import append_intents, intent

logger = logging.getLogger(__name__)
OPEN_TRANSFER_STATES = ("preparing", "scheduled", "applying", "cancelling")
NO_OPEN_TRANSFER = {"room_transfer.state": {"$nin": list(OPEN_TRANSFER_STATES)}}
WORKER_INTERVAL = 30
WORKER_LEASE = timedelta(minutes=2)


def unit_charges(unit: dict) -> dict:
    charges = {
        "monthly_rent": unit.get("monthly_rent"),
        "security_deposit": unit.get("security_deposit", 0),
        "maintenance_charge": unit.get("maintenance_charge", 0),
    }
    if any(type(value) not in (float, int) or not isfinite(value) or value < 0 for value in charges.values()):
        raise HTTPException(409, "Set valid charges for this room before assigning it")
    return charges


def pending_transfer_view(assignment: dict) -> dict:
    plan = assignment["room_transfer"]
    return {key: plan[key] for key in (
        "id", "state", "effective_date", "unit_id", "unit_number", "property_name", "room_number", "bed_number",
    )}


def transfer_intent(source, plan, stage):
    return append_intents(intent(
        "occupancy.updated", f"transfer_{stage}", version=plan["id"], recipient_id=source["tenant_id"],
        property_id=plan["property_id"], unit_id=plan["unit_id"], source_property_id=source["property_id"],
    ))


async def schedule_transfer(db, source: dict, unit: dict, building: dict, data) -> dict:
    scope = {"organization_id": source["organization_id"]}
    day = data.joining_date.isoformat()
    if data.joining_date < occupancy_today():
        raise HTTPException(422, "Choose today or a later transfer date")
    if source["unit_id"] == str(unit["_id"]):
        raise HTTPException(409, "Choose a different room or bed")
    if source.get("joining_date") and source["joining_date"] > day:
        raise HTTPException(422, "The transfer cannot be before the current move-in date")
    notice = source.get("planned_vacate_date")
    if notice and day > notice:
        raise HTTPException(409, "Choose a date on or before the current room’s vacate date, or update the notice first")
    if unit.get("status") not in (None, UnitStatus.VACANT) or await db.tenant_assignments.find_one(
        {**scope, "unit_id": str(unit["_id"]), "is_active": True}, {"_id": 1},
    ):
        raise HTTPException(409, "The destination is no longer vacant")
    now = utcnow()
    charges = unit_charges(unit)
    if data.expected_charges and data.expected_charges.model_dump() != charges:
        raise HTTPException(409, "The destination charges changed. Refresh the room list")
    source_unit = await db.units.find_one({**scope, "_id": ObjectId(source["unit_id"])})
    if not source_unit:
        raise HTTPException(409, "The tenant’s current room could not be found")
    hold = active_hold(source_unit, now)
    if hold and ObjectId.is_valid(hold["id"]):
        booking = await db.room_bookings.find_one({**scope, "_id": ObjectId(hold["id"])}, {"move_in_date": 1})
        if booking and booking.get("move_in_date", day) < day:
            raise HTTPException(409, "The current room has an earlier booking. Choose an earlier transfer date")

    plan = {
        "id": str(ObjectId()), "state": "preparing", "created_at": now, "effective_date": day,
        "unit_id": str(unit["_id"]), "unit_number": unit["unit_number"], "property_id": unit["property_id"],
        "property_name": building["name"], "room_number": unit.get("room_number"), "bed_number": unit.get("bed_number"),
        "rent_due_day": data.rent_due_day, **charges,
    }
    source_key = {**scope, "_id": source["_id"], "room_transfer.id": plan["id"]}
    claimed = await db.tenant_assignments.update_one(
        {**scope, "_id": source["_id"], "is_active": True, "planned_vacate_date": notice, **NO_OPEN_TRANSFER},
        {"$set": {"room_transfer": plan}},
    )
    if not claimed.matched_count:
        raise HTTPException(409, "The current assignment changed or already has a scheduled transfer")
    dest_key = {**scope, "_id": unit["_id"]}
    reserved = await db.units.update_one(
        {**dest_key, "status": unit.get("status"), "updated_at": unit.get("updated_at"), **unheld_filter(now)},
        {"$set": {"transfer_hold": {"id": plan["id"]}}},
    )
    if not reserved.matched_count:
        await db.tenant_assignments.update_one(
            {**source_key, "room_transfer.state": "preparing"},
            {"$set": {"room_transfer.state": "cancelled"}},
        )
        raise HTTPException(409, "The destination changed or is held for another booking or transfer")
    await db.tenant_assignments.update_one(
        {**source_key, "room_transfer.state": "preparing"},
        {"$set": {"room_transfer.state": "scheduled"},
         **(transfer_intent(source, plan, "scheduled") if data.joining_date > occupancy_today() else {})},
    )
    plan["state"] = "scheduled"
    if data.joining_date == occupancy_today() and await apply_transfer(db, source["_id"]):
        plan["state"] = "completed"
    return pending_transfer_view({"room_transfer": plan})


async def cancel_transfer(db, source: dict):
    plan = source["room_transfer"]
    scope = {"organization_id": source["organization_id"]}
    change = await db.tenant_assignments.update_one(
        {**scope, "_id": source["_id"], "is_active": True, "room_transfer.id": plan["id"], "room_transfer.state": "scheduled"},
        {"$set": {"room_transfer.state": "cancelling"}},
    )
    if not change.matched_count:
        raise HTTPException(409, "The transfer is already being processed")
    await _finish_cancellation(db, {**source, "room_transfer": {**plan, "state": "cancelling"}})


async def _finish_cancellation(db, source):
    plan = source["room_transfer"]
    scope = {"organization_id": source["organization_id"]}
    await db.units.update_one(
        {**scope, "_id": ObjectId(plan["unit_id"]), "transfer_hold.id": plan["id"]},
        {"$unset": {"transfer_hold": ""}},
    )
    await db.tenant_assignments.update_one(
        {**scope, "_id": source["_id"], "room_transfer.id": plan["id"], "room_transfer.state": "cancelling"},
        {"$set": {"room_transfer.state": "cancelled"}, **transfer_intent(source, plan, "cancelled")},
    )


def _due_transfers(now):
    return {"$or": [
        {"room_transfer.state": "scheduled", "room_transfer.effective_date": {"$lte": occupancy_today().isoformat()}},
        {"room_transfer.state": "applying", "room_transfer.lease_until": {"$lte": now}},
    ]}


async def apply_transfer(db, source_id) -> bool:
    now = utcnow()
    source = await db.tenant_assignments.find_one_and_update(
        {"_id": source_id, **_due_transfers(now)},
        {"$set": {"room_transfer.state": "applying", "room_transfer.lease_until": now + WORKER_LEASE}},
        return_document=ReturnDocument.AFTER,
    )
    if not source:
        return False

    plan = source["room_transfer"]
    scope = {"organization_id": source["organization_id"]}
    dest_id, assignment_id = ObjectId(plan["unit_id"]), ObjectId(plan["id"])
    source_key = {**scope, "_id": source_id, "room_transfer.id": plan["id"], "room_transfer.state": "applying"}
    dest_key = {**scope, "_id": dest_id, "transfer_hold.id": plan["id"]}
    new_assignment = await db.tenant_assignments.find_one({**scope, "_id": assignment_id})

    if not new_assignment or new_assignment.get("transfer_activation_pending"):
        if not await db.units.find_one(dest_key, {"_id": 1}):
            raise RuntimeError("Transfer destination is missing its reservation")
        if source["is_active"]:
            locked = await db.units.update_one(
                {**scope, "_id": ObjectId(source["unit_id"]), "room_transfer_release": {"$in": [None, plan["id"]]}},
                {"$set": {"room_transfer_release": plan["id"]}},
            )
            if not locked.matched_count:
                raise RuntimeError("Transfer source is missing or has a conflicting reservation")
        await db.tenant_assignments.update_one(
            {**scope, "_id": assignment_id},
            {"$setOnInsert": {
                "tenant_id": source["tenant_id"], "unit_id": plan["unit_id"], "property_id": plan["property_id"],
                "joining_date": plan["effective_date"], "is_active": False, "created_at": now,
                "transfer_activation_pending": True,
                "transfer_from_assignment_id": str(source_id),
                **{key: plan[key] for key in ("monthly_rent", "maintenance_charge", "security_deposit", "rent_due_day")},
            }},
            upsert=True,
        )
        await db.units.update_one(dest_key, {"$set": {"status": UnitStatus.OCCUPIED, "updated_at": now}})
        ended = await db.tenant_assignments.update_one(
            source_key, {"$set": {"is_active": False, "vacated_date": plan["effective_date"]}},
        )
        if not ended.matched_count:
            return False
        await db.tenant_assignments.update_one(
            {**scope, "_id": assignment_id, "transfer_activation_pending": True},
            {"$set": {"is_active": True}, "$unset": {"transfer_activation_pending": ""}},
        )

    await db.units.update_one(
        {**scope, "_id": ObjectId(source["unit_id"]), "room_transfer_release": plan["id"]},
        {"$set": {"status": UnitStatus.VACANT, "updated_at": now}, "$unset": {"room_transfer_release": ""}},
    )
    await db.units.update_one(dest_key, {"$unset": {"transfer_hold": ""}})
    await db.tenant_assignments.update_one(
        source_key, {"$set": {"room_transfer.state": "completed"}, "$unset": {"room_transfer.lease_until": ""},
                     **transfer_intent(source, plan, "completed")},
    )
    return True


async def process_due_transfers(db):
    now = utcnow()
    async for source in db.tenant_assignments.find({"room_transfer.state": {"$in": ["preparing", "cancelling"]}}):
        plan = source["room_transfer"]
        if plan["state"] == "cancelling":
            await _finish_cancellation(db, source)
        elif plan["created_at"].replace(tzinfo=now.tzinfo) <= now - WORKER_LEASE:
            held = await db.units.find_one({"_id": ObjectId(plan["unit_id"]), "organization_id": source["organization_id"],
                                            "transfer_hold.id": plan["id"]}, {"_id": 1})
            await db.tenant_assignments.update_one(
                {"_id": source["_id"], "room_transfer.id": plan["id"], "room_transfer.state": "preparing"},
                {"$set": {"room_transfer.state": "scheduled" if held else "cancelled"},
                 **(transfer_intent(source, plan, "scheduled")
                    if held and plan["effective_date"] > occupancy_today().isoformat() else {})},
            )
    async for source in db.tenant_assignments.find(_due_transfers(now), {"_id": 1}):
        try:
            await apply_transfer(db, source["_id"])
        except Exception:
            logger.exception("Could not complete room transfer for assignment %s", source["_id"])


async def run_room_transfers(db):
    while True:
        try:
            await process_due_transfers(db)
        except Exception:
            logger.exception("Room transfer worker could not check scheduled transfers")
        await asyncio.sleep(WORKER_INTERVAL)
