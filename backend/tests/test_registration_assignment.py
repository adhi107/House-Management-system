from asyncio import gather
from datetime import timedelta
from uuid import uuid4

import pytest
from bson import ObjectId

from app.database.connection import get_db
from app.services.unit_occupancy import occupancy_today
from tests.test_multitenancy import auth_tokens, client, setup_db


async def test_register_and_assign_saves_only_the_winner_and_respects_booking_holds(client, auth_tokens):
    db = get_db()
    owner = await db.users.find_one({"username": "owner"})
    org_id = owner["organization_id"]
    headers = {"Authorization": f"Bearer {auth_tokens['owner_a']}"}
    other = {"Authorization": f"Bearer {auth_tokens['owner_b']}"}
    property_id = ObjectId()
    property_key = str(property_id)
    charges = {"monthly_rent": 6500, "security_deposit": 0, "maintenance_charge": 325}
    today = occupancy_today().isoformat()
    unique = uuid4().hex[:7]
    title = f"Assignment test {unique}"
    await db.properties.insert_one({"_id": property_id, "organization_id": org_id, "name": title})
    created = await client.post("/api/v1/units", headers=headers, json={
        "property_id": property_key, "unit_number": "G02", "floor_number": 0, "unit_type": "Room",
        "sharing_capacity": 2, **charges,
    })
    assert created.status_code == 201, created.text
    first, second = created.json()["data"]["bed_ids"]

    def tenant(number, unit_id=first):
        return {
            "full_name": f"{title} {number}", "phone": f"98{int(unique, 16):07d}{number}",
            "email": f"initial-{unique}-{number}@example.com",
            "create_portal_access": True, "portal_password": "Temporary123",
            "assignment": {"property_id": property_key, "unit_id": unit_id, "joining_date": today,
                           "rent_due_day": 9, "expected_charges": charges},
        }

    try:
        response = await client.post("/api/v1/tenants", headers=other, json=tenant(1))
        assert response.status_code == 404
        stale = tenant(2)
        stale["assignment"]["expected_charges"] = {**charges, "monthly_rent": 1}
        response = await client.post("/api/v1/tenants", headers=headers, json=stale)
        assert response.status_code == 409
        assert await db.tenants.find_one({"email": stale["email"]}) is None

        people = [tenant(3), tenant(4)]
        replies = await gather(*(client.post("/api/v1/tenants", headers=headers, json=person) for person in people))
        assert sorted(reply.status_code for reply in replies) == [201, 409], [reply.text for reply in replies]
        winner = next(reply.json()["data"] for reply in replies if reply.status_code == 201)
        assert winner["unit_id"] == first
        loser = people[next(index for index, reply in enumerate(replies) if reply.status_code == 409)]
        assert await db.tenants.find_one({"email": loser["email"]}) is None
        assert await db.users.find_one({"email": loser["email"]}) is None
        assignment = await db.tenant_assignments.find_one({"tenant_id": winner["id"], "is_active": True})
        assert assignment["unit_id"] == first and assignment["rent_due_day"] == 9
        assert {key: assignment[key] for key in charges} == charges
        assert await db.users.find_one({"email": winner["portal_login_id"], "must_change_password": True})

        rooms = (await client.get("/api/v1/room-bookings/rooms")).json()["data"]
        offer = next(room for room in rooms if room["id"] == second)
        applicant = tenant(5, second)
        application = await client.post("/api/v1/room-bookings/requests", json={
            "request_key": str(uuid4()), "unit_id": second, "quote": offer["quote"], "move_in_date": today,
            "full_name": applicant["full_name"], "phone": applicant["phone"],
        })
        assert application.status_code == 201, application.text
        booking_id = application.json()["id"]
        denied = await client.post("/api/v1/tenants", headers=headers, json=tenant(6, second))
        assert denied.status_code == 409 and "held" in denied.json()["detail"]
        accepted = await client.put(f"/api/v1/room-bookings/requests/{booking_id}", headers=headers, json={"action": "confirm"})
        assert accepted.status_code == 200
        applicant["booking_id"] = booking_id
        assigned = await client.post("/api/v1/tenants", headers=headers, json=applicant)
        assert assigned.status_code == 201, assigned.text
        assert assigned.json()["data"]["unit_id"] == second
        assert (await db.room_bookings.find_one({"_id": ObjectId(booking_id)}))["status"] == "assigned"
        assert not (await db.units.find_one({"_id": ObjectId(second)})).get("booking_hold")
    finally:
        await db.notifications.delete_many({"type": "room_booking", "message": {"$regex": f"^{title}"}})
        await db.room_bookings.delete_many({"property_id": property_key})
        await db.tenant_assignments.delete_many({"property_id": property_key})
        await db.units.delete_many({"property_id": property_key})
        for number in range(1, 7):
            email = tenant(number)["email"]
            await db.tenants.delete_one({"email": email})
            await db.users.delete_one({"email": email})
        await db.properties.delete_one({"_id": property_id})


@pytest.mark.parametrize("existing_profile", [False, True])
async def test_accepted_booking_onboards_before_the_current_tenant_vacates(client, auth_tokens, existing_profile):
    db = get_db()
    owner = await db.users.find_one({"username": "owner"})
    headers = {"Authorization": f"Bearer {auth_tokens['owner_a']}"}
    other = {"Authorization": f"Bearer {auth_tokens['owner_b']}"}
    property_id = ObjectId()
    property_key = str(property_id)
    unique = uuid4().hex[:8]
    title = f"Future booking {unique}"
    today = occupancy_today()
    move_in = (today + timedelta(days=7)).isoformat()
    digits = f"98{int(unique, 16) % 10**8:08d}"
    occupant = {"full_name": f"{title} Current", "phone": f"7{digits}", "email": f"{unique}-current@example.com"}
    applicant = {"full_name": f"{title} Applicant", "phone": digits, "email": f"{unique}-applicant@example.com"}
    emails = {"$in": [occupant["email"], applicant["email"]]}
    await db.properties.insert_one({"_id": property_id, "organization_id": owner["organization_id"], "name": title})

    try:
        response = await client.post("/api/v1/units", headers=headers, json={
            "property_id": property_key, "unit_number": "101", "floor_number": 1, "unit_type": "1BHK",
            "monthly_rent": 12000, "security_deposit": 24000, "maintenance_charge": 800,
        })
        assert response.status_code == 201, response.text
        unit_id = response.json()["data"]["id"]
        assignment = {"property_id": property_key, "unit_id": unit_id, "joining_date": today.isoformat()}
        response = await client.post("/api/v1/tenants", headers=headers, json={**occupant, "assignment": assignment})
        assert response.status_code == 201, response.text
        current_tenant_id = response.json()["data"]["id"]
        response = await client.put(f"/api/v1/units/{unit_id}/move-out-notice", headers=headers, json={"planned_vacate_date": move_in})
        assert response.status_code == 200, response.text

        if existing_profile:
            formatted = f"{digits[:5]} {digits[5:]}"
            response = await client.post("/api/v1/tenants", headers=headers, json={**applicant, "phone": formatted})
            assert response.status_code == 201, response.text
            existing_id = response.json()["data"]["id"]

        offers = (await client.get("/api/v1/room-bookings/rooms")).json()["data"]
        offer = next(room for room in offers if room["id"] == unit_id)
        assert offer["expected"] and offer["available_on"] == move_in
        response = await client.post("/api/v1/room-bookings/requests", json={
            **applicant, "request_key": str(uuid4()), "unit_id": unit_id, "quote": offer["quote"], "move_in_date": move_in,
        })
        assert response.status_code == 201, response.text
        booking_id = response.json()["id"]
        booking_url = f"/api/v1/room-bookings/requests/{booking_id}"
        response = await client.put(booking_url, headers=headers, json={"action": "confirm"})
        assert response.status_code == 200, response.text

        portal = {**applicant, "booking_id": booking_id, "create_portal_access": True, "portal_password": "Temporary123"}
        if existing_profile:
            portal["assignment"] = {**assignment, "joining_date": move_in}
        response = await client.post("/api/v1/tenants", headers=other, json=portal)
        assert response.status_code == 404
        response = await client.post("/api/v1/tenants", headers=headers, json=portal)
        assert response.status_code == 201, response.text
        profile = response.json()["data"]
        assert profile["booking_deferred"] and profile["unit_id"] is None
        assert profile["portal_login_id"] == applicant["email"]
        if existing_profile:
            assert profile["id"] == existing_id
        assert await db.tenants.count_documents({"email": applicant["email"]}) == 1
        response = await client.post("/api/v1/auth/login", json={"email": profile["portal_login_id"], "password": portal["portal_password"]})
        assert response.status_code == 200 and response.json()["must_change_password"] is True
        response = await client.get("/api/v1/room-bookings/requests", headers=headers, params={"request_id": booking_id})
        [booking] = response.json()["data"]
        assert booking["status"] == "confirmed" and booking["onboarded_tenant_id"] == profile["id"]
        unit_url = f"/api/v1/units/{unit_id}"
        unit = (await client.get(unit_url, headers=headers)).json()["data"]
        assert unit["tenant_id"] == current_tenant_id and unit["booking_request_id"] == booking_id
        assert (await client.post("/api/v1/tenants", headers=headers, json=portal)).status_code == 409

        assign_url = f"/api/v1/tenants/{profile['id']}/assign-booking/{booking_id}"
        assert (await client.post(assign_url, headers=other)).status_code == 404
        response = await client.post(assign_url, headers=headers)
        assert response.status_code == 409 and "occupied" in response.json()["detail"]
        response = await client.post(f"/api/v1/tenants/{current_tenant_id}/vacate", headers=headers)
        assert response.status_code == 200, response.text
        response = await client.post(assign_url, headers=headers)
        assert response.status_code == 200, response.text
        unit = (await client.get(unit_url, headers=headers)).json()["data"]
        assert unit["tenant_id"] == profile["id"] and "booking_request_id" not in unit
        assert (await db.room_bookings.find_one({"_id": ObjectId(booking_id)}))["status"] == "assigned"
    finally:
        await db.notifications.delete_many({"type": "room_booking", "message": {"$regex": f"^{title}"}})
        await db.room_bookings.delete_many({"property_id": property_key})
        await db.tenant_assignments.delete_many({"property_id": property_key})
        await db.units.delete_many({"property_id": property_key})
        await db.tenants.delete_many({"email": emails})
        await db.users.delete_many({"email": emails})
        await db.properties.delete_one({"_id": property_id})
