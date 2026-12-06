from datetime import date, datetime, time, timedelta
from hashlib import sha256
from math import isfinite
import json
import re
from typing import Literal
from uuid import UUID

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from pymongo.errors import DuplicateKeyError

from app.api.dependencies.auth import require_owner
from app.database.connection import get_db
from app.models.enums import OrganizationStatus, UnitStatus, UserRole
from app.services.booking_holds import active_hold, booking_time, unheld_filter
from app.services.whatsapp_events import PENDING, append_intents, intent
from app.services.whatsapp_payloads import hold_version
from app.services.unit_occupancy import INDIA_TIME, _active_assignments, move_out_notice_fields, occupancy_today
from app.utils.helpers import serialize_doc, utcnow

router = APIRouter(prefix="/room-bookings", tags=["Room bookings"])
CHARGES = ("monthly_rent", "maintenance_charge", "security_deposit")
HOLD_DURATION = timedelta(hours=24)


class RoomRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    request_key: UUID
    unit_id: str = Field(pattern=r"^[a-f0-9]{24}$")
    quote: str = Field(pattern=r"^[a-f0-9]{64}$")
    move_in_date: date
    full_name: str = Field(min_length=2, max_length=100)
    phone: str = Field(max_length=30)
    email: EmailStr | None = None
    permanent_address: str | None = Field(default=None, max_length=500)
    occupation: str | None = Field(default=None, max_length=100)
    owner: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{32}$")

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value):
        digits = re.sub(r"[\s+().-]", "", value)
        if not re.fullmatch(r"[0-9]{10,15}", digits):
            raise ValueError("Enter a phone number with 10 to 15 digits")
        return digits


class BookingAction(BaseModel):
    action: Literal["confirm", "release"]


async def _organizations(db, owner=None, organization_id=None):
    query = {"status": OrganizationStatus.ACTIVE}
    if organization_id is not None:
        if not ObjectId.is_valid(organization_id):
            return {}
        query["_id"] = ObjectId(organization_id)
    owner_filter = {"role": UserRole.OWNER, "is_active": {"$ne": False}}
    if owner:
        account = await db.users.find_one({**owner_filter, "portal_link_key": owner}, {"_id": 1, "organization_id": 1})
        if not account:
            raise HTTPException(404, "This booking link is no longer available")
        query["$or"] = [{"owner_user_id": str(account["_id"])}]
        if ObjectId.is_valid(account.get("organization_id")):
            query["$or"].append({"_id": ObjectId(account["organization_id"])})
    orgs = await db.organizations.find(query, {"owner_user_id": 1}).to_list(None)
    owner_ids = [ObjectId(o["owner_user_id"]) for o in orgs if ObjectId.is_valid(o.get("owner_user_id"))]
    active = {str(o["_id"]) async for o in db.users.find({**owner_filter, "_id": {"$in": owner_ids}}, {"_id": 1})}
    return {str(o["_id"]): o["owner_user_id"] for o in orgs if o.get("owner_user_id") in active}


async def _building_owners(db, buildings, organizations):
    owner_ids = {
        ObjectId(owner_id)
        for building in buildings
        for owner_id in (building.get("owner_id"), organizations.get(building.get("organization_id")))
        if ObjectId.is_valid(owner_id)
    }
    accounts = {
        str(account["_id"]): account async for account in db.users.find(
            {"_id": {"$in": list(owner_ids)}, "role": UserRole.OWNER, "is_active": {"$ne": False}},
            {"organization_id": 1, "phone": 1},
        )
    }
    result = {}
    for building in buildings:
        org_id = building["organization_id"]
        org_owner = organizations[org_id]
        owner_id = building.get("owner_id")
        account = accounts.get(owner_id)
        if not account or (owner_id != org_owner and account.get("organization_id") != org_id):
            owner_id = org_owner
            account = accounts.get(owner_id, {})
        phone = building.get("booking_contact_phone") or account.get("phone")
        if not isinstance(phone, str) or not re.fullmatch(r"\+?[0-9(). -]{10,30}", phone.strip()):
            phone = None
        elif not 10 <= len(re.sub(r"[^0-9]", "", phone)) <= 15:
            phone = None
        result[str(building["_id"])] = (owner_id, phone.strip() if phone else None)
    return result


def _listing(unit, building, assignment, today):
    unit_status = unit.get("status")
    if unit_status not in (None, UnitStatus.VACANT, UnitStatus.OCCUPIED):
        return None
    if not building or unit.get("organization_id") != building.get("organization_id"):
        return None
    occupancy = bool(assignment) or unit_status == UnitStatus.OCCUPIED
    available_on = move_out_notice_fields(assignment, today)["available_on"] if occupancy else today.isoformat()
    if not available_on:
        return None
    amounts = {name: unit.get(name) for name in CHARGES}
    if any(type(value) not in (int, float) or not isfinite(value) or value < 0 for value in amounts.values()):
        return None
    room = {
        "id": str(unit["_id"]),
        "unit_number": unit["unit_number"],
        "floor_number": unit.get("floor_number"),
        "unit_type": unit.get("unit_type"),
        **{key: unit.get(key) for key in ("room_group_id", "room_number", "bed_number", "sharing_capacity")},
        "property_id": unit["property_id"],
        "property_name": building["name"],
        "city": building.get("city"),
        "available_on": available_on,
        "expected": occupancy,
        **amounts,
    }
    room["quote"] = sha256(json.dumps(room, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return room


def _booking_id(raw):
    if not ObjectId.is_valid(raw):
        raise HTTPException(404, "Room request not found")
    return ObjectId(raw)


@router.get("/rooms")
async def available_rooms(
    response: Response,
    owner: str | None = Query(default=None, pattern=r"^[A-Za-z0-9_-]{32}$"),
    db=Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    today, now = occupancy_today(), utcnow()
    owners = await _organizations(db, owner)
    rooms = []
    org_filter = {"organization_id": {"$in": list(owners)}}
    units = await db.units.find(org_filter).to_list(None)
    buildings = {
        str(p["_id"]): p async for p in db.properties.find(
            org_filter, {"organization_id": 1, "owner_id": 1, "booking_contact_phone": 1, "name": 1, "property_type": 1, "address": 1, "city": 1, "state": 1, "pincode": 1},
        )
    }
    by_org = {}
    shared_rooms = {}
    for unit in units:
        by_org.setdefault(unit["organization_id"], []).append(unit)
    for org_id, org_units in by_org.items():
        assignments = await _active_assignments(db, org_id, org_units)
        for unit in org_units:
            building = buildings.get(unit.get("property_id"))
            if not building or building["organization_id"] != org_id:
                continue
            assignment = assignments.get(str(unit["_id"]), {})
            hold = active_hold(unit, now) or unit.get("transfer_hold") or unit.get("room_transfer_release")
            listing = _listing(unit, building, assignment, today) if not hold else None
            if listing:
                rooms.append(listing)
            group_id = unit.get("room_group_id")
            if group_id:
                group = shared_rooms.setdefault(group_id, {
                    "id": group_id, "room_number": unit["room_number"], "property_id": unit["property_id"],
                    "sharing_capacity": unit["sharing_capacity"], "floor_number": unit.get("floor_number"),
                    "occupied_beds": 0, "available_beds": 0, "held_beds": 0, "expected_beds": 0,
                })
                occupied = bool(assignment) or unit.get("status") == UnitStatus.OCCUPIED
                group["occupied_beds"] += int(occupied)
                group["held_beds"] += int(bool(hold) and not occupied)
                if listing:
                    group["expected_beds" if listing["expected"] else "available_beds"] += 1
    rooms.sort(key=lambda room: (room["expected"], room["available_on"], room["property_name"], room["unit_number"]))
    contacts = await _building_owners(db, buildings.values(), owners)
    options = [
        {"id": identifier, "owner_phone": contacts[identifier][1],
         **{field: building.get(field) for field in ("name", "property_type", "address", "city", "state", "pincode")}}
        for identifier, building in buildings.items()
    ]
    options.sort(key=lambda building: (building["name"], building["city"] or ""))
    groups = sorted(shared_rooms.values(), key=lambda room: (room["property_id"], room["floor_number"] or 0, room["room_number"]))
    return {"today": today.isoformat(), "buildings": options, "data": rooms, "shared_rooms": groups}


async def _notify_owner(db, booking):
    space = (
        f"Room {booking['room_number']} · Bed {booking['bed_number']}"
        if booking.get("room_number") else f"Flat {booking['unit_number']}"
    )
    message = f"{booking['property_name']} · {space} · Move-in requested for {booking['move_in_date']}."
    await db.notifications.update_one(
        {"_id": booking["_id"]},
        {"$setOnInsert": {
            "user_id": booking["owner_id"], "organization_id": booking["organization_id"],
            "type": "room_booking", "title": "New room booking", "message": message,
            "booking_id": str(booking["_id"]), "read": False, "created_at": booking["created_at"],
        }},
        upsert=True,
    )


@router.post("/requests", status_code=201)
async def request_room(data: RoomRequest, response: Response, db=Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    booking_id = ObjectId(data.request_key.hex[:24])
    unit_id = ObjectId(data.unit_id)
    previous = await db.room_bookings.find_one({"_id": booking_id})
    if previous:
        if previous["status"] not in ("pending", "confirmed") or booking_time(previous["hold_until"]) <= utcnow():
            raise HTTPException(409, "This booking hold is no longer active")
        if (previous["unit_id"], previous["phone"], previous["move_in_date"]) != (
            data.unit_id, data.phone, data.move_in_date.isoformat(),
        ):
            raise HTTPException(409, "This request has already been used")
        await _notify_owner(db, previous)
        return {"id": str(booking_id), "move_in_date": previous["move_in_date"]}

    today, now = occupancy_today(), utcnow()
    if data.move_in_date < today:
        raise HTTPException(422, "Choose today or a later move-in date")
    unavailable = HTTPException(409, "This room or its pricing has changed. Refresh availability and choose again.")
    unit = await db.units.find_one({"_id": unit_id})
    if not unit or not ObjectId.is_valid(unit.get("property_id")) or active_hold(unit, now) or unit.get("transfer_hold") or unit.get("room_transfer_release"):
        raise unavailable
    org_id = unit.get("organization_id")
    owners = await _organizations(db, data.owner, org_id) if org_id else {}
    if org_id not in owners:
        raise unavailable
    building = await db.properties.find_one({"_id": ObjectId(unit["property_id"]), "organization_id": org_id})
    assignments = await _active_assignments(db, org_id, [unit])
    room = _listing(unit, building, assignments.get(data.unit_id, {}), today)
    if not room or room["quote"] != data.quote:
        raise unavailable
    move_in_date = data.move_in_date.isoformat()
    if move_in_date < room["available_on"]:
        raise HTTPException(422, "Choose a move-in date on or after the room's availability date")

    contacts = await _building_owners(db, [building], owners)
    hold_until = now + HOLD_DURATION
    hold = {"id": str(booking_id), "expires_at": hold_until}
    unit_key = {"_id": unit_id, "organization_id": org_id}
    locked = await db.units.update_one({
        **unit_key, "status": unit.get("status"), "updated_at": unit.get("updated_at"),
        "property_id": unit["property_id"], **unheld_filter(now),
    }, {"$set": {"booking_hold": hold}})
    if not locked.modified_count:
        raise unavailable
    record = {
        **{k: v for k, v in room.items() if k not in ("quote", "id")},
        "_id": booking_id, "unit_id": data.unit_id, "organization_id": org_id, "owner_id": contacts[unit["property_id"]][0],
        **data.model_dump(include={"full_name", "phone", "email", "occupation", "permanent_address"}),
        "move_in_date": move_in_date, "status": "pending", "hold_until": hold_until, "created_at": now,
    }
    record[PENDING] = [
        intent("booking.action_required", "pending", version="pending", role="owner", recipient_id=record["owner_id"]),
        intent("booking.status_changed", "expired", version=hold_version(hold_until),
               role="applicant", recipient_id=str(booking_id), when=hold_until),
    ]
    try:
        await db.room_bookings.insert_one(record)
    except DuplicateKeyError:
        await db.units.update_one({**unit_key, "booking_hold.id": hold["id"]}, {"$unset": {"booking_hold": ""}})
        raise HTTPException(409, "This request has already been used") from None
    except Exception:
        # Keep a successfully persisted hold if the database lost its response.
        if not await db.room_bookings.find_one({"_id": booking_id}):
            await db.units.update_one({**unit_key, "booking_hold.id": hold["id"]}, {"$unset": {"booking_hold": ""}})
            raise
    await _notify_owner(db, record)
    return {"id": str(booking_id), "move_in_date": move_in_date}


def booking_dashboard_filter(org_id, property_id=None):
    query = {"organization_id": org_id, "status": "pending", "hold_until": {"$gt": utcnow()}}
    if property_id:
        query["property_id"] = property_id
    return query


@router.get("/requests")
async def owner_requests(
    response: Response,
    page: int = Query(default=1, ge=1, le=100000),
    request_id: str | None = None,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    query = {"organization_id": current_owner["organization_id"]}
    if request_id:
        query["_id"] = _booking_id(request_id)
    data = []
    now = utcnow()
    async for record in db.room_bookings.find(query).sort([("created_at", -1), ("_id", -1)]).skip((page - 1) * 30).limit(31):
        item = serialize_doc(record)
        item["id"] = item.pop("_id")
        for field in ("hold_until", "created_at"):
            item[field] = booking_time(record[field]).isoformat()
        item.pop("owner_id", None)
        item.pop("organization_id", None)
        if record["status"] in ("pending", "confirmed") and booking_time(record["hold_until"]) <= now:
            item["status"] = "expired"
        data.append(item)
    return {"data": data[:30], "has_next": len(data) > 30}


@router.put("/requests/{booking_id}")
async def review_request(
    booking_id: str,
    data: BookingAction,
    current_owner=Depends(require_owner),
    db=Depends(get_db),
):
    query = {"_id": _booking_id(booking_id), "organization_id": current_owner["organization_id"]}
    booking = await db.room_bookings.find_one(query)
    if not booking:
        raise HTTPException(404, "Room request not found")
    if booking["status"] not in ("pending", "confirmed"):
        raise HTTPException(409, "This request has already been closed")
    now = utcnow()
    unit_query = {
        "_id": ObjectId(booking["unit_id"]), "organization_id": query["organization_id"],
        "booking_hold.id": booking_id,
    }
    if data.action == "release":
        await db.units.update_one(unit_query, {"$unset": {"booking_hold": ""}})
        update = {"$set": {"status": "released"}}
        if booking_time(booking["hold_until"]) > now:
            update.update(append_intents(intent(
                "booking.status_changed", "released", version="released", role="applicant", recipient_id=booking_id,
            )))
        await db.room_bookings.update_one({**query, "status": {"$in": ["pending", "confirmed"]}}, update)
    else:
        move_in = date.fromisoformat(booking["move_in_date"])
        unit = await db.units.find_one(unit_query)
        if not unit:
            raise HTTPException(409, "The hold is no longer active")
        building = await db.properties.find_one({"_id": ObjectId(booking["property_id"]), "organization_id": query["organization_id"]})
        assignments = await _active_assignments(db, query["organization_id"], [unit])
        current = _listing(unit, building, assignments.get(booking["unit_id"], {}), occupancy_today())
        if not current or current["available_on"] > booking["move_in_date"] or any(current[key] != booking[key] for key in CHARGES):
            raise HTTPException(409, "Availability or pricing changed since the request. Reject it to release the hold.")
        hold_until = max(now + HOLD_DURATION, datetime.combine(move_in, time.max, INDIA_TIME))
        result = await db.units.update_one(
            {**unit_query, "booking_hold.expires_at": {"$gt": now}},
            {"$set": {"booking_hold.expires_at": hold_until}},
        )
        if not result.matched_count:
            raise HTTPException(409, "The hold has expired or is no longer active")
        await db.room_bookings.update_one(
            {**query, "status": {"$in": ["pending", "confirmed"]}},
            {"$set": {"status": "confirmed", "hold_until": hold_until}, **append_intents(
                intent("booking.status_changed", "confirmed", version="confirmed",
                       role="applicant", recipient_id=booking_id),
                intent("booking.status_changed", "expired", version=hold_version(hold_until),
                       role="applicant", recipient_id=booking_id, when=hold_until),
            )},
        )
    return {"success": True}
