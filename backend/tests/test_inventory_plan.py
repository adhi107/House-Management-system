from uuid import uuid4

from bson import ObjectId

from app.database.connection import get_db
from tests.test_multitenancy import auth_tokens, client, setup_db


async def test_building_plan_creates_ground_floor_and_exact_per_bed_inventory(client, auth_tokens):
    db = get_db()
    owner = {"Authorization": f"Bearer {auth_tokens['owner_a']}"}
    other = {"Authorization": f"Bearer {auth_tokens['owner_b']}"}
    building_path = "/api/v1/properties"
    ground = {
        "unit_number": "G01", "floor_number": 0, "unit_type": "AC Room", "sharing_capacity": 2,
        "monthly_rent": 4500, "security_deposit": 8000, "maintenance_charge": 250,
        "bed_pricing": [
            {"monthly_rent": 4200.50, "security_deposit": 0, "maintenance_charge": 175},
            {"monthly_rent": 5900, "security_deposit": 10000, "maintenance_charge": 600},
        ],
    }
    office = {
        "unit_number": "201", "floor_number": 2, "unit_type": "Office",
        "monthly_rent": 15500, "security_deposit": 31000, "maintenance_charge": 0,
    }
    request = {
        "name": f"Floor plan {uuid4().hex[:8]}", "property_type": "co_living",
        "address": "42 Layout Main Road", "city": "Hyderabad", "state": "Telangana", "pincode": "500001",
        "first_floor": 0, "total_floors": 3, "inventory": [ground, office],
    }
    for invalid_inventory in (
        [ground, {**office, "unit_number": "g01/b1"}],
        [{**ground, "bed_pricing": ground["bed_pricing"][:1]}, office],
        [ground, {**office, "floor_number": 3}],
    ):
        response = await client.post(building_path, headers=owner, json={**request, "inventory": invalid_inventory})
        assert response.status_code == 422, response.text
    assert await db.properties.count_documents({"name": request["name"]}) == 0

    created = await client.post(building_path, headers=owner, json=request)
    assert created.status_code == 201, created.text
    property_id = created.json()["data"]["id"]
    try:
        assert created.json()["data"]["inventory_count"] == 3
        detail = await client.get(f"{building_path}/{property_id}", headers=owner)
        assert detail.status_code == 200, detail.text
        data = detail.json()["data"]
        assert data["first_floor"] == 0 and data["total_floors"] == 3
        floors = {floor["floor_number"]: floor["units"] for floor in data["floors"]}
        assert set(floors) == {0, 2}
        beds = sorted(floors[0], key=lambda unit: unit["bed_number"])
        assert len({bed["room_group_id"] for bed in beds}) == 1
        assert [
            (bed["unit_number"], bed["monthly_rent"], bed["security_deposit"], bed["maintenance_charge"], bed["status"])
            for bed in beds
        ] == [("G01/B1", 4200.5, 0, 175, "vacant"), ("G01/B2", 5900, 10000, 600, "vacant")]
        assert floors[2][0]["unit_number"] == "201"
        assert floors[2][0]["unit_type"] == "Office"
        assert "sharing_capacity" not in floors[2][0]
        assert (await client.get(f"{building_path}/{property_id}", headers=other)).status_code == 404

        published = (await client.get("/api/v1/room-bookings/rooms")).json()["data"]
        offers = {unit["unit_number"]: unit for unit in published if unit["property_id"] == property_id}
        assert offers["G01/B1"]["monthly_rent"] == 4200.5
        assert offers["G01/B2"]["maintenance_charge"] == 600
    finally:
        await db.units.delete_many({"property_id": property_id})
        await db.properties.delete_one({"_id": ObjectId(property_id)})
