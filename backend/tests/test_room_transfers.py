from asyncio import gather
from datetime import timedelta
from uuid import uuid4

from bson import ObjectId

from app.database.connection import get_db
from app.services import room_transfers
from app.services.unit_occupancy import occupancy_today
from tests.test_multitenancy import auth_tokens, client, setup_db


async def test_future_transfer_reserves_destination_and_preserves_assignment_and_invoices(client, auth_tokens, monkeypatch):
    db = get_db()
    owner = await db.users.find_one({"username": "owner"})
    org = owner["organization_id"]
    headers = {"Authorization": f"Bearer {auth_tokens['owner_a']}"}
    unrelated = {"Authorization": f"Bearer {auth_tokens['owner_b']}"}
    today = occupancy_today()
    future = today + timedelta(days=7)
    monkeypatch.setattr(room_transfers, "occupancy_today", lambda: today)
    prop = ObjectId()
    prop_key = str(prop)
    tenant_ids = []
    await db.properties.insert_one({"_id": prop, "organization_id": org, "name": "Transfer test hostel"})

    async def room(number, rent):
        result = await client.post("/api/v1/units", headers=headers, json={
            "property_id": prop_key, "unit_number": number, "floor_number": 0, "unit_type": "Room",
            "sharing_capacity": 1, "monthly_rent": rent, "security_deposit": 0, "maintenance_charge": 250,
        })
        assert result.status_code == 201, result.text
        return result.json()["data"]["id"]

    async def resident(label, unit_id=None):
        data = {"full_name": label, "phone": str(9000000000 + int(uuid4().hex[:7], 16))}
        if unit_id:
            data["assignment"] = {"unit_id": unit_id, "property_id": prop_key, "joining_date": today.isoformat()}
        response = await client.post("/api/v1/tenants", headers=headers, json=data)
        assert response.status_code == 201, response.text
        tenant_ids.append(response.json()["data"]["id"])
        return tenant_ids[-1]

    async def offers():
        return {row["id"] for row in (await client.get("/api/v1/room-bookings/rooms")).json()["data"]}

    try:
        old_id, dest_id, alternate_id = await room("A", 6000), await room("B", 7200), await room("C", 9000)
        tenant = await resident("Transfer test tenant", old_id)
        other = await resident("Transfer competition")
        detail_path = f"/api/v1/tenants/{tenant}"
        transfer_path = f"{detail_path}/room-transfer"
        profile = (await client.get(detail_path, headers=headers)).json()["data"]
        original_id = profile["tenant_assignment_id"]
        data = {"source_assignment_id": original_id, "unit_id": dest_id, "property_id": prop_key,
                "joining_date": future.isoformat(), "rent_due_day": 9}

        assert (await client.post(transfer_path, headers=unrelated, json=data)).status_code == 404
        assert (await client.post(transfer_path, headers=headers, json={**data, "unit_id": old_id})).status_code == 409
        past = {**data, "joining_date": (today - timedelta(days=1)).isoformat()}
        assert (await client.post(transfer_path, headers=headers, json=past)).status_code == 422

        scheduled = await client.post(transfer_path, headers=headers, json=data)
        assert scheduled.status_code == 201, scheduled.text
        pending = scheduled.json()["data"]
        assert pending["state"] == "scheduled" and pending["effective_date"] == future.isoformat()
        profile = (await client.get(detail_path, headers=headers)).json()["data"]
        assert profile["unit_id"] == old_id
        assert profile["pending_room_transfer"]["id"] == pending["id"]
        assert dest_id not in await offers()
        assert (await client.delete(f"/api/v1/units/{dest_id}", headers=headers)).status_code == 409
        denied = await client.post("/api/v1/tenants/assign", headers=headers, json={
            "tenant_id": other, "unit_id": dest_id, "property_id": prop_key, "joining_date": today.isoformat(), "monthly_rent": 7200,
        })
        assert denied.status_code == 409
        assert (await client.post(f"{detail_path}/vacate", headers=headers)).status_code == 409

        cancelled = await client.delete(f"{transfer_path}/{pending['id']}", headers=headers)
        assert cancelled.status_code == 200, cancelled.text
        assert dest_id in await offers()
        assert (await client.post(transfer_path, headers=headers, json=data)).status_code == 201

        billing_month = future.strftime("%Y-%m")
        invoice = await db.rent_invoices.insert_one({
            "organization_id": org, "property_id": prop_key, "tenant_id": tenant,
            "unit_id": old_id, "billing_month": billing_month, "invoice_number": f"TRANSFER-{uuid4().hex}",
            "total_amount": 6250,
        })
        await room_transfers.process_due_transfers(db)
        assert (await client.get(detail_path, headers=headers)).json()["data"]["unit_id"] == old_id

        monkeypatch.setattr(room_transfers, "occupancy_today", lambda: future)
        await gather(room_transfers.process_due_transfers(db), room_transfers.process_due_transfers(db))
        current = (await client.get(detail_path, headers=headers)).json()["data"]
        assert current["unit_id"] == dest_id and current["pending_room_transfer"] is None
        assert current["rent_due_day"] == 9 and current["monthly_rent"] == 7200
        ended = await db.tenant_assignments.find_one({"_id": ObjectId(original_id)})
        assert ended["is_active"] is False and ended["vacated_date"] == future.isoformat()
        assert await db.tenant_assignments.count_documents({"tenant_id": tenant, "is_active": True}) == 1
        assert old_id in await offers() and dest_id not in await offers()
        billing = await client.post("/api/v1/rent/generate", headers=headers, json={
            "tenant_id": tenant, "billing_month": billing_month, "notify_tenants": False,
        })
        assert billing.status_code == 200, billing.text
        assert await db.rent_invoices.count_documents({"tenant_id": tenant, "billing_month": billing_month}) == 1
        assert (await db.rent_invoices.find_one({"_id": invoice.inserted_id}))["total_amount"] == 6250

        immediate = await client.post(transfer_path, headers=headers, json={
            **data, "source_assignment_id": current["tenant_assignment_id"], "unit_id": alternate_id,
        })
        assert immediate.status_code == 201 and immediate.json()["data"]["state"] == "completed", immediate.text
        assert (await client.get(detail_path, headers=headers)).json()["data"]["unit_id"] == alternate_id
        assert dest_id in await offers()
    finally:
        await db.rent_invoices.delete_many({"property_id": prop_key})
        await db.tenant_assignments.delete_many({"property_id": prop_key})
        await db.tenants.delete_many({"_id": {"$in": [ObjectId(tenant) for tenant in tenant_ids]}})
        await db.units.delete_many({"property_id": prop_key})
        await db.properties.delete_one({"_id": prop})
