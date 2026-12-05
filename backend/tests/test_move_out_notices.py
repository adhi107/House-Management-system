from datetime import datetime, timezone
from uuid import uuid4

from bson import ObjectId

from app.database.connection import get_db
from app.services import unit_occupancy
from tests.test_multitenancy import auth_tokens, client, setup_db


async def test_move_out_notice_reports_day_and_preserves_occupancy(client, auth_tokens, monkeypatch):
    # UTC is still December 4, but the owner's calendar is on December 5.
    monkeypatch.setattr(unit_occupancy, "utcnow", lambda: datetime(2026, 12, 4, 19, tzinfo=timezone.utc))
    db = get_db()
    owner = await db.users.find_one({"username": "owner"})
    org_scope = {"organization_id": owner["organization_id"]}
    property_id, tenant_id = ObjectId(), ObjectId()
    owner_headers = {"Authorization": f"Bearer {auth_tokens['owner_a']}"}
    other_owner_headers = {"Authorization": f"Bearer {auth_tokens['owner_b']}"}
    tenant_headers = {"Authorization": f"Bearer {auth_tokens['tenant_a']}"}
    await db.properties.insert_one({"_id": property_id, **org_scope, "name": "Notice test property"})
    created_unit = await client.post("/api/v1/units", headers=owner_headers, json={
        "property_id": str(property_id),
        "unit_number": f"N-{uuid4().hex[:8]}",
        "floor_number": 0,
        "unit_type": "Studio",
        "monthly_rent": 5000,
    })
    assert created_unit.status_code == 201, created_unit.text
    unit_id = ObjectId(created_unit.json()["data"]["id"])
    unit_path = f"/api/v1/units/{unit_id}"
    notice_path = f"{unit_path}/move-out-notice"
    summary_path = "/api/v1/dashboard/summary"
    assignment = {
        "unit_id": str(unit_id),
        "tenant_id": str(tenant_id),
        "property_id": str(property_id),
        "joining_date": "2026-12-01",
        "monthly_rent": 5000,
    }
    await db.tenants.insert_one({"_id": tenant_id, **org_scope, "full_name": "Notice test tenant"})

    try:
        unit_filter = {**org_scope, "_id": unit_id}
        assert (await db.units.find_one(unit_filter))["status"] == "vacant"
        await db.units.update_one(unit_filter, {"$unset": {"status": ""}})
        vacant_list = await client.get("/api/v1/units", headers=owner_headers, params={
            "property_id": str(property_id), "status": "vacant",
        })
        assert vacant_list.json()["data"][0]["status"] == "vacant"
        today = {"planned_vacate_date": "2026-12-05"}
        assert (await client.put(notice_path, headers=owner_headers, json=today)).status_code == 409
        assert (await client.put(notice_path, headers=other_owner_headers, json=today)).status_code == 404
        assert (await client.put(notice_path, headers=tenant_headers, json=today)).status_code == 403
        assigned = await client.post("/api/v1/tenants/assign", headers=owner_headers, json=assignment)
        assert assigned.status_code == 200, assigned.text
        await db.units.update_one(unit_filter, {"$unset": {"status": ""}})
        assert (await client.delete(unit_path, headers=owner_headers)).status_code == 400

        for invalid in ({}, {"planned_vacate_date": "2026-02-30"}, {"planned_vacate_date": "2026-12-05T00:00:00"}):
            assert (await client.put(notice_path, headers=owner_headers, json=invalid)).status_code == 422
        created = await client.put(notice_path, headers=owner_headers, json=today)
        assert created.status_code == 200, created.text
        saved = created.json()["data"]
        assert saved["status"] == "occupied"
        assert saved["days_until_vacate"] == 0
        assert saved["available_on"] == "2026-12-05"
        previous_assignment_id = saved["tenant_assignment_id"]
        guard = {"tenant_assignment_id": previous_assignment_id, "tenant_id": str(tenant_id)}

        unit_list = await client.get("/api/v1/units", headers=owner_headers, params={"property_id": str(property_id), "status": "occupied"})
        assert unit_list.json()["data"][0]["planned_vacate_date"] == "2026-12-05"
        property_detail = await client.get(f"/api/v1/properties/{property_id}", headers=owner_headers)
        floor_unit = property_detail.json()["data"]["floors"][0]["units"][0]
        assert floor_unit["planned_vacate_date"] == "2026-12-05"
        assert floor_unit["tenant_name"] == "Notice test tenant"

        past = await client.put(notice_path, headers=owner_headers, json={**guard, "planned_vacate_date": "2026-12-04"})
        assert past.status_code == 200, past.text
        assert past.json()["data"]["days_until_vacate"] == -1
        assert past.json()["data"]["available_on"] is None
        summary = await client.get(summary_path, headers=owner_headers, params={"property_id": str(property_id)})
        assert summary.status_code == 200, summary.text
        data = summary.json()["data"]
        assert data["occupied_units"] == 1
        assert data["vacant_units"] == 0
        [room] = data["upcoming_available_rooms"]
        assert room["id"] == str(unit_id)
        assert room["property_name"] == "Notice test property"
        assert room["days_until_vacate"] == -1
        assert room["available_on"] is None
        other_summary = await client.get(summary_path, headers=other_owner_headers)
        assert str(unit_id) not in {room["id"] for room in other_summary.json()["data"]["upcoming_available_rooms"]}

        cleared = await client.put(notice_path, headers=owner_headers, json={**guard, "planned_vacate_date": None})
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["data"]["planned_vacate_date"] is None
        future = {**guard, "planned_vacate_date": "2026-12-08"}
        edited = await client.put(notice_path, headers=owner_headers, json=future)
        assert edited.status_code == 200, edited.text
        assert edited.json()["data"]["days_until_vacate"] == 3

        vacated = await client.post(f"/api/v1/tenants/{tenant_id}/vacate", headers=owner_headers)
        assert vacated.status_code == 200, vacated.text
        after_vacate = (await client.get(unit_path, headers=owner_headers)).json()["data"]
        assert after_vacate["status"] == "vacant"
        assert after_vacate["planned_vacate_date"] is None
        archived = await db.tenant_assignments.find_one({"_id": ObjectId(previous_assignment_id)})
        assert archived["is_active"] is False
        assert archived["planned_vacate_date"] == "2026-12-08"

        reassigned = await client.post("/api/v1/tenants/assign", headers=owner_headers, json=assignment)
        assert reassigned.status_code == 200, reassigned.text
        assert (await client.put(notice_path, headers=owner_headers, json=future)).status_code == 409
        current = (await client.get(unit_path, headers=owner_headers)).json()["data"]
        assert current["tenant_assignment_id"] != previous_assignment_id
        assert current["planned_vacate_date"] is None
        after_reassign = await client.get(summary_path, headers=owner_headers, params={"property_id": str(property_id)})
        assert after_reassign.json()["data"]["upcoming_available_rooms"] == []
    finally:
        await db.tenant_assignments.delete_many({**org_scope, "unit_id": str(unit_id)})
        await db.tenants.delete_one({**org_scope, "_id": tenant_id})
        await db.units.delete_one({**org_scope, "_id": unit_id})
        await db.properties.delete_one({**org_scope, "_id": property_id})
