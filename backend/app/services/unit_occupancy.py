from datetime import date, timedelta, timezone

from bson import ObjectId

from app.models.enums import UnitStatus
from app.services.booking_holds import active_hold
from app.utils.helpers import serialize_doc, utcnow


INDIA_TIME = timezone(timedelta(hours=5, minutes=30))
NEWEST_ASSIGNMENT_FIRST = [("created_at", -1), ("_id", -1)]


def occupancy_today() -> date:
    return utcnow().astimezone(INDIA_TIME).date()


def move_out_notice_fields(assignment: dict, today: date) -> dict:
    planned_date = assignment.get("planned_vacate_date")
    try:
        days = (date.fromisoformat(planned_date) - today).days
    except (TypeError, ValueError):
        return {"planned_vacate_date": None, "days_until_vacate": None, "available_on": None}

    return {
        "planned_vacate_date": planned_date,
        "days_until_vacate": days,
        "available_on": planned_date if days >= 0 else None,
    }


async def unit_views(db, org_id: str, units: list[dict]) -> list[dict]:
    possible_occupancies = [unit for unit in units if unit.get("status") in (None, UnitStatus.OCCUPIED, UnitStatus.VACANT)]
    assignments = await _active_assignments(db, org_id, possible_occupancies)
    tenant_ids = {a.get("tenant_id") for a in assignments.values()}
    tenants = await _related_records(db.tenants, org_id, tenant_ids, {"full_name": 1, "phone": 1})
    property_ids = {unit.get("property_id") for unit in units}
    properties = await _related_records(db.properties, org_id, property_ids, {"name": 1})

    today = occupancy_today()
    result = []
    for unit in units:
        view = serialize_doc(unit)
        view["id"] = view.pop("_id")
        view.pop("booking_hold", None)
        view["transfer_reserved"] = bool(view.pop("transfer_hold", None))
        view.pop("room_transfer_release", None)
        hold = active_hold(unit, utcnow())
        if hold:
            view["booking_request_id"] = hold["id"]
        assignment = assignments.get(view["id"], {})
        if assignment:
            view["status"] = UnitStatus.OCCUPIED
        elif view.get("status") is None:
            view["status"] = UnitStatus.VACANT
        tenant = tenants.get(assignment.get("tenant_id"))
        prop = properties.get(unit.get("property_id"))
        if tenant:
            view["tenant_id"] = str(tenant["_id"])
            view["tenant_name"] = tenant.get("full_name")
            view["tenant_phone"] = tenant.get("phone")
        if prop:
            view["property_name"] = prop.get("name")
        view["tenant_assignment_id"] = str(assignment["_id"]) if assignment else None
        view.update(move_out_notice_fields(assignment, today))
        result.append(view)
    return result


async def unit_inventory(db, unit_filter: dict) -> dict:
    rows = await db.units.aggregate([
        {"$match": unit_filter},
        {"$group": {"_id": "$status", "count": {"$sum": 1}, "rent": {"$sum": "$monthly_rent"}}},
    ]).to_list(None)
    by_status = {row["_id"]: row for row in rows}
    occupied = by_status.get(UnitStatus.OCCUPIED, {})
    occupied_count = occupied.get("count", 0)
    vacant_count = by_status.get(UnitStatus.VACANT, {}).get("count", 0)
    monthly_rent = occupied.get("rent", 0)
    if None in by_status:
        # Older create requests left status unset. Active assignments identify occupied records.
        legacy_units = await db.units.find({**unit_filter, "status": None}, {"monthly_rent": 1}).to_list(None)
        assignments = await _active_assignments(db, unit_filter["organization_id"], legacy_units)
        occupied_count += len(assignments)
        vacant_count += len(legacy_units) - len(assignments)
        monthly_rent += sum(unit.get("monthly_rent") or 0 for unit in legacy_units if str(unit["_id"]) in assignments)

    return {
        "total_units": sum(row["count"] for row in rows),
        "occupied_units": occupied_count,
        "vacant_units": vacant_count,
        "monthly_rent": monthly_rent,
    }


async def unit_is_occupied(db, org_id: str, unit: dict) -> bool:
    status = unit.get("status")
    if status is not None:
        return status == UnitStatus.OCCUPIED
    return bool(await _active_assignments(db, org_id, [unit]))


async def upcoming_available_rooms(db, unit_filter: dict) -> list[dict]:
    org_id = unit_filter["organization_id"]
    unit_ids = await db.tenant_assignments.distinct("unit_id", {
        "organization_id": org_id,
        "is_active": True,
        "planned_vacate_date": {"$type": "string"},
    })
    if not unit_ids:
        return []

    units = await db.units.find({
        **unit_filter,
        "_id": {"$in": [ObjectId(value) for value in unit_ids if ObjectId.is_valid(value)]},
        "status": {"$in": [UnitStatus.OCCUPIED, None]},
    }).to_list(None)
    views = await unit_views(db, org_id, units)
    fields = (
        "id", "unit_number", "room_number", "bed_number", "property_id", "property_name", "tenant_name",
        "planned_vacate_date", "days_until_vacate", "available_on",
    )
    rooms = [{key: unit.get(key) for key in fields} for unit in views if unit["planned_vacate_date"]]
    return sorted(rooms, key=lambda room: (room["days_until_vacate"], room["unit_number"], room["id"]))


async def _active_assignments(db, org_id: str, units: list[dict]) -> dict:
    if not units:
        return {}
    active = db.tenant_assignments.find({
        "organization_id": org_id,
        "unit_id": {"$in": [str(unit["_id"]) for unit in units]},
        "is_active": True,
    }).sort(NEWEST_ASSIGNMENT_FIRST)
    assignments = {}
    async for assignment in active:
        assignments.setdefault(assignment["unit_id"], assignment)
    return assignments


async def _related_records(collection, org_id: str, ids: set, fields: dict) -> dict:
    object_ids = [ObjectId(value) for value in ids if ObjectId.is_valid(value)]
    if not object_ids:
        return {}
    records = collection.find({"organization_id": org_id, "_id": {"$in": object_ids}}, fields)
    return {str(record["_id"]): record async for record in records}
