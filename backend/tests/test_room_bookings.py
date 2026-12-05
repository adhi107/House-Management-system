from asyncio import gather
from datetime import timedelta
from uuid import uuid4

from bson import ObjectId

from app.database.connection import get_db
from app.services.unit_occupancy import occupancy_today
from tests.test_multitenancy import auth_tokens, client, setup_db


async def test_booking_holds_follow_building_availability_and_owner_decisions(client, auth_tokens):
    db = get_db()
    owner = await db.users.find_one({"username": "owner"})
    org = owner["organization_id"]
    property_id, unit_id, future_id = ObjectId(), ObjectId(), ObjectId()
    owner_headers = {"Authorization": f"Bearer {auth_tokens['owner_a']}"}
    other_headers = {"Authorization": f"Bearer {auth_tokens['owner_b']}"}
    tenant_headers = {"Authorization": f"Bearer {auth_tokens['tenant_a']}"}
    book = "/api/v1/room-bookings"
    requests = f"{book}/requests"
    today = occupancy_today()
    future_date = (today + timedelta(days=7)).isoformat()
    await db.properties.insert_one({
        "_id": property_id, "organization_id": org, "name": "Booking test building",
        "address": "42 Test Road", "city": "Hyderabad", "pincode": "500001",
    })
    unit = {
        "organization_id": org, "property_id": str(property_id), "floor_number": 0, "unit_type": "Studio",
        "monthly_rent": 12500, "maintenance_charge": 650, "security_deposit": 25000,
    }
    await db.units.insert_many([
        {**unit, "_id": unit_id, "unit_number": "QA-0", "status": "vacant"},
        {**unit, "_id": future_id, "unit_number": "QA-1", "status": "occupied"},
    ])
    await db.tenant_assignments.insert_one({
        "organization_id": org, "unit_id": str(future_id), "property_id": str(property_id),
        "tenant_id": str(ObjectId()), "is_active": True, "planned_vacate_date": future_date,
    })

    property_path = f"/api/v1/properties/{property_id}"
    contact_phone = "+91 99000 11002"
    wrong_owner_edit = await client.put(property_path, headers=other_headers, json={"booking_contact_phone": "+91 99000 44999"})
    assert wrong_owner_edit.status_code == 404
    saved = await client.put(property_path, headers=owner_headers, json={"booking_contact_phone": contact_phone})
    assert saved.status_code == 200, saved.text

    async def catalogue():
        response = await client.get(f"{book}/rooms")
        assert response.status_code == 200, response.text
        result = response.json()
        building = next(item for item in result["buildings"] if item["id"] == str(property_id))
        assert building["address"] == "42 Test Road"
        assert building["owner_phone"] == contact_phone
        return {row["id"]: row for row in result["data"] if row["property_id"] == str(property_id)}

    def application(room, phone, move_in_date):
        return {
            "request_key": str(uuid4()), "unit_id": room["id"], "quote": room["quote"],
            "move_in_date": move_in_date, "full_name": "Booking applicant", "phone": phone,
        }

    try:
        rooms = await catalogue()
        flat, future = rooms[str(unit_id)], rooms[str(future_id)]
        assert not flat["expected"]
        assert future["expected"] and future["available_on"] == future_date
        assert (flat["monthly_rent"], flat["maintenance_charge"], flat["security_deposit"]) == (12500, 650, 25000)
        assert "tenant_id" not in future and "booking_hold" not in flat

        too_early = application(future, "9888888810", today.isoformat())
        assert (await client.post(requests, json=too_early)).status_code == 422
        stale = {**application(flat, "9888888811", today.isoformat()), "quote": "0" * 64}
        assert (await client.post(requests, json=stale)).status_code == 409

        applicants = [application(flat, phone, today.isoformat()) for phone in ("9888888812", "9888888813")]
        replies = await gather(*(client.post(requests, json=item) for item in applicants))
        assert sorted(reply.status_code for reply in replies) == [201, 409], [reply.text for reply in replies]
        index = next(i for i, reply in enumerate(replies) if reply.status_code == 201)
        booking_id = replies[index].json()["id"]
        assert (await client.post(requests, json=applicants[index])).json()["id"] == booking_id
        assert str(unit_id) not in await catalogue()
        assert await db.notifications.count_documents({"booking_id": booking_id}) == 1
        assert await db.tenants.count_documents({"organization_id": org, "phone": applicants[index]["phone"]}) == 0

        filtered = f"{requests}?request_id={booking_id}"
        assert (await client.get(filtered, headers=tenant_headers)).status_code == 403
        assert (await client.get(filtered, headers=other_headers)).json()["data"] == []
        assert (await client.get(filtered, headers=owner_headers)).json()["data"][0]["status"] == "pending"
        decision = f"{requests}/{booking_id}"
        assert (await client.put(decision, headers=other_headers, json={"action": "release"})).status_code == 404
        dashboard = await client.get(f"/api/v1/dashboard/summary?property_id={property_id}", headers=owner_headers)
        assert dashboard.status_code == 200, dashboard.text
        assert dashboard.json()["data"]["room_requests"][0]["id"] == booking_id

        accepted = await client.put(decision, headers=owner_headers, json={"action": "confirm"})
        assert accepted.status_code == 200, accepted.text
        assert str(unit_id) not in await catalogue()
        rejected = await client.put(decision, headers=owner_headers, json={"action": "release"})
        assert rejected.status_code == 200, rejected.text
        assert str(unit_id) in await catalogue()
        assert (await client.get(filtered, headers=owner_headers)).json()["data"][0]["status"] == "released"

        held_future = await client.post(requests, json=application(future, "9888888814", future_date))
        assert held_future.status_code == 201, held_future.text
        assert (await db.units.find_one({"_id": future_id}))["status"] == "occupied"
        assert str(future_id) not in await catalogue()
    finally:
        await db.room_bookings.delete_many({"property_id": str(property_id)})
        await db.notifications.delete_many({"type": "room_booking", "message": {"$regex": "^Booking test building ·"}})
        await db.tenant_assignments.delete_many({"property_id": str(property_id)})
        await db.units.delete_many({"property_id": str(property_id)})
        await db.properties.delete_one({"_id": property_id})


async def test_four_sharing_tracks_each_bed_independently(client, auth_tokens):
    db = get_db()
    owner = await db.users.find_one({"username": "owner"})
    headers = {"Authorization": f"Bearer {auth_tokens['owner_a']}"}
    scope = {"organization_id": owner["organization_id"]}
    property_id = ObjectId()
    property_key = str(property_id)
    today = occupancy_today()
    await db.properties.insert_one({"_id": property_id, **scope, "name": "Shared QA hostel", "property_type": "hostel"})
    tenants = [ObjectId() for _ in range(4)]
    await db.tenants.insert_many([
        {"_id": tenant, **scope, "full_name": f"Resident {i}", "phone": f"977777708{i}"}
        for i, tenant in enumerate(tenants)
    ])
    rooms_url = "/api/v1/room-bookings/rooms"
    try:
        room = {
            "property_id": property_key, "unit_number": "G4", "floor_number": 0, "unit_type": "Room",
            "sharing_capacity": 4, "monthly_rent": 6200, "security_deposit": 0, "maintenance_charge": 300,
        }
        response = await client.post("/api/v1/units", headers=headers, json=room)
        assert response.status_code == 201, response.text
        beds = response.json()["data"]["bed_ids"]
        assert len(set(beds)) == 4
        duplicate = await client.post("/api/v1/units", headers=headers, json=room)
        assert duplicate.status_code == 409
        invalid = await client.post("/api/v1/units", headers=headers, json={**room, "unit_number": "G9", "sharing_capacity": 6})
        assert invalid.status_code == 422

        async def assign(bed, tenant):
            response = await client.post("/api/v1/tenants/assign", headers=headers, json={
                "tenant_id": str(tenant), "unit_id": bed, "property_id": property_key,
                "monthly_rent": 6200, "maintenance_charge": 300, "security_deposit": 0,
                "joining_date": today.isoformat(),
            })
            assert response.status_code == 200, response.text

        await assign(beds[0], tenants[0])
        await assign(beds[1], tenants[1])
        catalogue = (await client.get(rooms_url)).json()
        group = next(x for x in catalogue["shared_rooms"] if x["property_id"] == property_key)
        assert (group["sharing_capacity"], group["occupied_beds"], group["available_beds"]) == (4, 2, 2)
        offer = next(row for row in catalogue["data"] if row["id"] == beds[2])
        assert (offer["bed_number"], offer["room_number"], offer["security_deposit"], offer["maintenance_charge"]) == (3, "G4", 0, 300)

        booked = await client.post("/api/v1/room-bookings/requests", json={
            "request_key": str(uuid4()), "unit_id": offer["id"], "quote": offer["quote"],
            "move_in_date": today.isoformat(), "full_name": "Bed applicant", "phone": "9888887727",
        })
        assert booked.status_code == 201, booked.text
        room_data = (await client.get(rooms_url)).json()
        offer_ids = {row["id"] for row in room_data["data"]}
        assert beds[2] not in offer_ids and beds[3] in offer_ids

        rejected = await client.put(f"/api/v1/room-bookings/requests/{booked.json()['id']}", headers=headers, json={"action": "release"})
        assert rejected.status_code == 200
        await assign(beds[2], tenants[2])
        await assign(beds[3], tenants[3])
        room_data = (await client.get(rooms_url)).json()
        group = next(x for x in room_data["shared_rooms"] if x["property_id"] == property_key)
        assert group["occupied_beds"] == 4 and group["available_beds"] == 0
        assert not any(row["property_id"] == property_key for row in room_data["data"])

        future = today + timedelta(days=2)
        notice = await client.put(f"/api/v1/units/{beds[0]}/move-out-notice", headers=headers, json={"planned_vacate_date": future.isoformat()})
        assert notice.status_code == 200, notice.text
        room_data = (await client.get(rooms_url)).json()
        group = next(x for x in room_data["shared_rooms"] if x["property_id"] == property_key)
        assert group["occupied_beds"] == 4 and group["expected_beds"] == 1
        future_offers = [row for row in room_data["data"] if row["property_id"] == property_key]
        assert [(row["id"], row["available_on"]) for row in future_offers] == [(beds[0], future.isoformat())]
    finally:
        await db.notifications.delete_many({"type": "room_booking", "message": {"$regex": "^Shared QA hostel ·"}})
        await db.room_bookings.delete_many({"property_id": property_key})
        await db.tenant_assignments.delete_many({"property_id": property_key})
        await db.tenants.delete_many({"_id": {"$in": tenants}})
        await db.units.delete_many({"property_id": property_key})
        await db.properties.delete_one({"_id": property_id})
