from bson import ObjectId


async def resident_brand(db, organization: dict, tenant_id: str) -> dict:
    organization_id = str(organization["_id"])
    assignment = await db.tenant_assignments.find_one(
        {"organization_id": organization_id, "tenant_id": tenant_id, "is_active": True},
        {"property_id": 1},
    )
    property_id = assignment.get("property_id") if assignment else None
    building = None
    if ObjectId.is_valid(property_id):
        building = await db.properties.find_one(
            {"_id": ObjectId(property_id), "organization_id": organization_id},
            {"name": 1, "logo_image": 1},
        )
    return {
        "name": building["name"] if building else organization["name"],
        "logo_image": (building or {}).get("logo_image") or organization.get("logo_image"),
    }
