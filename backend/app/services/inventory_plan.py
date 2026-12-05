from itertools import repeat

from bson import ObjectId

from app.models.enums import UnitStatus
from app.schemas.unit import UnitLayout


def inventory_records(layout: UnitLayout, scope: dict, now) -> list[dict]:
    unit = {
        **layout.model_dump(exclude={"sharing_capacity", "bed_pricing", "unit_number"}),
        **scope,
        "status": UnitStatus.VACANT,
        "created_at": now,
        "updated_at": now,
    }
    if layout.sharing_capacity is None:
        return [{**unit, "_id": ObjectId(), "unit_number": layout.unit_number}]

    group_id = str(ObjectId())
    charges = (price.model_dump() for price in layout.bed_pricing) if layout.bed_pricing else repeat({})
    return [{
        **unit, **price, "_id": ObjectId(), "unit_number": f"{layout.unit_number}/B{bed}",
        "room_number": layout.unit_number, "room_group_id": group_id,
        "sharing_capacity": layout.sharing_capacity, "bed_number": bed,
    } for bed, price in zip(range(1, layout.sharing_capacity + 1), charges)]
