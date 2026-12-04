"""
PropertyHub Multi-Tenant Security & Isolation Test Suite
"""
from asyncio import gather
from base64 import b64encode
from datetime import datetime, timezone
from io import BytesIO
from uuid import uuid4

import pytest
from bson import ObjectId
from httpx import AsyncClient, ASGITransport
from PIL import Image
from app.api.routes import dashboard
from app.main import app
from app.config.settings import settings
from app.database.connection import connect_db, close_db, get_db


@pytest.fixture(autouse=True)
async def setup_db():
    await connect_db()
    yield
    await close_db()


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
async def auth_tokens(client: AsyncClient):
    # 1. Super Admin
    sa_res = await client.post("/api/v1/auth/login", json={"email": "superadmin", "password": "12345"})
    assert sa_res.status_code == 200, f"Super admin login failed: {sa_res.text}"
    sa_token = sa_res.json()["access_token"]

    # 2. Owner A (Apex Group)
    oa_res = await client.post("/api/v1/auth/login", json={"email": "owner", "password": "12345"})
    assert oa_res.status_code == 200, f"Owner A login failed: {oa_res.text}"
    oa_token = oa_res.json()["access_token"]

    # 3. Owner B (BlueHorizon)
    ob_res = await client.post("/api/v1/auth/login", json={"email": "owner2", "password": "12345"})
    assert ob_res.status_code == 200, f"Owner B login failed: {ob_res.text}"
    ob_token = ob_res.json()["access_token"]

    # 4. Tenant A
    ta_res = await client.post("/api/v1/auth/login", json={"email": "tenant", "password": "12345"})
    assert ta_res.status_code == 200, f"Tenant A login failed: {ta_res.text}"
    ta_token = ta_res.json()["access_token"]

    # 5. Tenant B
    tb_res = await client.post("/api/v1/auth/login", json={"email": "tenant2", "password": "12345"})
    assert tb_res.status_code == 200, f"Tenant B login failed: {tb_res.text}"
    tb_token = tb_res.json()["access_token"]

    return {
        "super_admin": sa_token,
        "owner_a": oa_token,
        "owner_b": ob_token,
        "tenant_a": ta_token,
        "tenant_b": tb_token,
    }


# ================================================
# TEST 1: Super Admin Access & Management
# ================================================

async def test_super_admin_platform_dashboard(client: AsyncClient, auth_tokens: dict):
    headers = {"Authorization": f"Bearer {auth_tokens['super_admin']}"}
    res = await client.get("/api/v1/super-admin/dashboard", headers=headers)
    assert res.status_code == 200
    data = res.json()["data"]
    assert "stats" in data
    assert data["stats"]["total_organizations"] >= 2
    assert data["stats"]["total_owners"] >= 2


async def test_super_admin_can_list_and_create_orgs(client: AsyncClient, auth_tokens: dict):
    headers = {"Authorization": f"Bearer {auth_tokens['super_admin']}"}
    res = await client.get("/api/v1/super-admin/organizations", headers=headers)
    assert res.status_code == 200
    orgs = res.json()["data"]
    assert len(orgs) >= 2


async def test_super_admin_can_create_and_share_owner_brand(client: AsyncClient, auth_tokens: dict):
    admin_headers = {"Authorization": f"Bearer {auth_tokens['super_admin']}"}
    owner_headers = {"Authorization": f"Bearer {auth_tokens['owner_a']}"}
    organization_code = f"TEST-{uuid4().hex[:10]}"
    owner_email = f"{organization_code.lower()}@example.com"
    db = get_db()

    logo_stream = BytesIO()
    Image.new("RGB", (1, 1), "navy").save(logo_stream, format="PNG")
    logo = "data:image/png;base64," + b64encode(logo_stream.getvalue()).decode("ascii")

    org = await client.post(
        "/api/v1/super-admin/organizations",
        json={"name": "Branding Test Organization", "organization_code": organization_code},
        headers=admin_headers,
    )
    assert org.status_code == 200
    org_id = org.json()["data"]["id"]
    try:
        created = await client.post(
            "/api/v1/super-admin/owners",
            json={
                "full_name": "Branding Test Owner",
                "email": owner_email,
                "phone": "555-0190",
                "organization_id": org_id,
                "password": "Brand-owner-test-2026",
                "logo_image": logo,
            },
            headers=admin_headers,
        )
        assert created.status_code == 200
        owner_id = created.json()["data"]["id"]
        link_path = f"/api/v1/super-admin/owners/{owner_id}/portal-link"
        update_path = f"/api/v1/super-admin/owners/{owner_id}"
        assert (await client.post(link_path, headers=owner_headers)).status_code == 403

        links = await gather(*[client.post(link_path, headers=admin_headers) for _ in range(2)])
        assert all(link.status_code == 200 for link in links)
        invite = links[0].json()["data"]["portal_link_key"]
        assert len(invite) == 32
        assert links[1].json()["data"]["portal_link_key"] == invite

        await db.users.update_one(
            {"_id": ObjectId(owner_id)},
            {"$set": {"password_hash": "legacy-hash", "refresh_token": "private-token"}},
        )
        listed = await client.get(
            "/api/v1/super-admin/owners",
            params={"organization_id": org_id},
            headers=admin_headers,
        )
        assert listed.status_code == 200
        record = listed.json()["data"][0]
        assert record["logo_image"] == logo
        assert record["portal_link_key"] == invite
        assert {"hashed_password", "password_hash", "refresh_token"}.isdisjoint(record)

        brand_path = "/api/v1/auth/owner-portal-brand"
        branded = await client.get(brand_path, params={"invite": invite})
        assert branded.status_code == 200
        assert branded.headers["cache-control"] == "no-store"
        assert branded.json() == {"name": "Branding Test Owner", "logo_image": logo}

        rename = await client.put(update_path, json={"full_name": "Renamed Owner"}, headers=admin_headers)
        assert rename.status_code == 200
        assert (await client.get(brand_path, params={"invite": invite})).json() == {
            "name": "Renamed Owner", "logo_image": logo,
        }

        removed = await client.put(update_path, json={"logo_image": None}, headers=admin_headers)
        assert removed.status_code == 200
        assert (await client.get(brand_path, params={"invite": invite})).json() == {
            "name": "Renamed Owner", "logo_image": None,
        }

        disabled = await client.put(update_path, json={"is_active": False}, headers=admin_headers)
        assert disabled.status_code == 200
        assert (await client.get(brand_path, params={"invite": invite})).status_code == 404
        assert (await client.post(link_path, headers=admin_headers)).status_code == 404
    finally:
        await db.users.delete_one({"email": owner_email, "organization_id": org_id})
        await db.audit_logs.delete_many({"organization_id": org_id})
        await db.organizations.delete_one({"_id": ObjectId(org_id)})


# ================================================
# TEST 2: Owner A vs Owner B Data Isolation
# ================================================

async def test_owner_a_cannot_access_owner_b_properties(client: AsyncClient, auth_tokens: dict):
    headers_a = {"Authorization": f"Bearer {auth_tokens['owner_a']}"}
    headers_b = {"Authorization": f"Bearer {auth_tokens['owner_b']}"}

    # 1. Owner B gets their properties (Palm Residency)
    res_b = await client.get("/api/v1/properties", headers=headers_b)
    assert res_b.status_code == 200
    props_b = res_b.json()["data"]
    assert len(props_b) > 0
    prop_b_id = props_b[0]["id"]
    prop_b_name = props_b[0]["name"]
    assert prop_b_name == "Palm Residency"

    # 2. Owner A lists properties -> must NOT see Palm Residency
    res_a = await client.get("/api/v1/properties", headers=headers_a)
    assert res_a.status_code == 200
    props_a = res_a.json()["data"]
    for p in props_a:
        assert p["id"] != prop_b_id
        assert p["name"] != "Palm Residency"

    # 3. Owner A tries direct IDOR access to Owner B's property -> must return 404
    res_idor = await client.get(f"/api/v1/properties/{prop_b_id}", headers=headers_a)
    assert res_idor.status_code == 404


async def test_owner_a_cannot_access_owner_b_units_or_tenants(client: AsyncClient, auth_tokens: dict):
    headers_a = {"Authorization": f"Bearer {auth_tokens['owner_a']}"}
    headers_b = {"Authorization": f"Bearer {auth_tokens['owner_b']}"}

    # Owner B gets tenant (Siddharth Verma)
    res_b_tenants = await client.get("/api/v1/tenants", headers=headers_b)
    assert res_b_tenants.status_code == 200
    tenants_b = res_b_tenants.json()["data"]
    assert len(tenants_b) > 0
    tenant_b_id = tenants_b[0]["id"]

    # Owner A lists tenants -> must not include Tenant B
    res_a_tenants = await client.get("/api/v1/tenants", headers=headers_a)
    assert res_a_tenants.status_code == 200
    for t in res_a_tenants.json()["data"]:
        assert t["id"] != tenant_b_id

    # Owner A direct IDOR access to Tenant B -> must return 404
    res_tenant_idor = await client.get(f"/api/v1/tenants/{tenant_b_id}", headers=headers_a)
    assert res_tenant_idor.status_code == 404


@pytest.mark.parametrize(
    ("current_time", "expected_months"),
    [
        (
            datetime(2026, 12, 31, tzinfo=timezone.utc),
            ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"],
        ),
        (
            datetime(2027, 1, 1, tzinfo=timezone.utc),
            ["2026-08", "2026-09", "2026-10", "2026-11", "2026-12", "2027-01"],
        ),
    ],
)
async def test_owner_dashboard_summary_across_year_boundary(
    client: AsyncClient, auth_tokens: dict, monkeypatch: pytest.MonkeyPatch, current_time, expected_months
):
    monkeypatch.setattr(dashboard, "utcnow", lambda: current_time)
    headers = {"Authorization": f"Bearer {auth_tokens['owner_a']}"}

    response = await client.get("/api/v1/dashboard/summary", headers=headers)

    assert response.status_code == 200
    trend = response.json()["data"]["monthly_trend"]
    assert [month["month_key"] for month in trend] == expected_months


# ================================================
# TEST 3: Tenant A vs Tenant B Isolation
# ================================================

async def test_tenant_isolation(client: AsyncClient, auth_tokens: dict):
    headers_ta = {"Authorization": f"Bearer {auth_tokens['tenant_a']}"}
    headers_tb = {"Authorization": f"Bearer {auth_tokens['tenant_b']}"}

    # Tenant A dashboard
    res_ta = await client.get("/api/v1/tenant-dashboard", headers=headers_ta)
    assert res_ta.status_code == 200
    data_ta = res_ta.json()["data"]
    assert data_ta["tenant"]["full_name"] == "Rajeev Adithya"
    assert data_ta["property"]["name"] == "Sunrise Heights"

    # Tenant B dashboard
    res_tb = await client.get("/api/v1/tenant-dashboard", headers=headers_tb)
    assert res_tb.status_code == 200
    data_tb = res_tb.json()["data"]
    assert data_tb["tenant"]["full_name"] == "Siddharth Verma"
    assert data_tb["property"]["name"] == "Palm Residency"


# ================================================
# TEST 4: Organization Suspension Protection
# ================================================

async def test_suspended_organization_mutation_is_blocked(client: AsyncClient, auth_tokens: dict):
    headers_sa = {"Authorization": f"Bearer {auth_tokens['super_admin']}"}
    headers_b = {"Authorization": f"Bearer {auth_tokens['owner_b']}"}

    # 1. Get Org B ID
    orgs_res = await client.get("/api/v1/super-admin/organizations?search=BlueHorizon", headers=headers_sa)
    assert orgs_res.status_code == 200
    org_b_id = orgs_res.json()["data"][0]["id"]

    # 2. Super Admin suspends Org B
    susp_res = await client.put(
        f"/api/v1/super-admin/organizations/{org_b_id}/status",
        json={"status": "suspended", "reason": "Billing overdue review"},
        headers=headers_sa,
    )
    assert susp_res.status_code == 200

    # 3. Owner B attempts to create a property while suspended -> must be 403 Forbidden!
    create_prop_res = await client.post(
        "/api/v1/properties",
        json={
            "name": "Unauthorized Tower",
            "address": "123 Suspended St",
            "city": "Bengaluru",
            "state": "Karnataka",
            "pincode": "560001",
            "total_floors": 2,
        },
        headers=headers_b,
    )
    assert create_prop_res.status_code == 403
    assert "SUSPENDED" in create_prop_res.json()["detail"]

    # 4. Super Admin restores Org B to active
    active_res = await client.put(
        f"/api/v1/super-admin/organizations/{org_b_id}/status",
        json={"status": "active"},
        headers=headers_sa,
    )
    assert active_res.status_code == 200

async def test_tenant_replaces_temporary_password_and_owner_can_reset(client: AsyncClient, auth_tokens: dict):
    owner_headers = {"Authorization": f"Bearer {auth_tokens['owner_a']}"}
    unique = uuid4()
    phone = str(8_000_000_000 + unique.int % 1_000_000_000)
    temporary = "TenantTemporary!42"
    replacement = "TenantReplacement!42"
    created = await client.post(
        "/api/v1/tenants",
        headers=owner_headers,
        json={"full_name": "Temporary Password Test", "phone": phone, "create_portal_access": True, "portal_password": temporary},
    )
    assert created.status_code == 201, created.text
    data = created.json()["data"]
    tenant_id = data["id"]
    db = get_db()

    try:
        edited = await client.put(
            f"/api/v1/tenants/{tenant_id}", headers=owner_headers,
            json={"full_name": "Updated Test Tenant", "permanent_address": "New address"},
        )
        assert edited.status_code == 200
        details = (await client.get(f"/api/v1/tenants/{tenant_id}", headers=owner_headers)).json()["data"]
        assert details["full_name"] == "Updated Test Tenant"
        assert details["portal_login_id"] == data["portal_login_id"]

        response = await client.post("/api/v1/auth/login", json={"email": phone, "password": temporary})
        assert response.status_code == 200
        assert response.json()["must_change_password"] is True
        headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
        assert (await client.get("/api/v1/tenant-dashboard", headers=headers)).status_code == 403

        changed = await client.post(
            "/api/v1/auth/change-password", headers=headers,
            json={"current_password": temporary, "new_password": replacement},
        )
        assert changed.status_code == 200
        token = changed.json()["data"]["access_token"]
        assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 401
        assert (await client.get("/api/v1/tenant-dashboard", headers={"Authorization": f"Bearer {token}"})).status_code == 200
        assert (await client.post("/api/v1/auth/login", json={"email": phone, "password": temporary})).status_code == 401

        reset = await client.put(
            f"/api/v1/tenants/{tenant_id}/portal-access", headers=owner_headers,
            json={"temporary_password": temporary},
        )
        assert reset.status_code == 200
        assert reset.json()["data"]["portal_link_key"] == data["portal_link_key"]
        assert (await client.post("/api/v1/auth/login", json={"email": phone, "password": replacement})).status_code == 401
        assert (await client.post("/api/v1/auth/login", json={"email": phone, "password": temporary})).json()["must_change_password"] is True
    finally:
        record = await db.tenants.find_one_and_delete({"_id": ObjectId(tenant_id)})
        if record and record.get("user_id"):
            await db.users.delete_one({"_id": ObjectId(record["user_id"]), "role": "tenant"})

async def test_tenant_submission_is_shared_only_with_its_owner(client: AsyncClient, auth_tokens: dict, tmp_path, monkeypatch):
    headers = {
        role: {"Authorization": f"Bearer {auth_tokens[role]}"}
        for role in ("owner_a", "owner_b", "tenant_a", "tenant_b")
    }
    db = get_db()
    tenant_user = await db.users.find_one({"username": "tenant"})
    tenant = await db.tenants.find_one({"user_id": str(tenant_user["_id"])})
    tenant_id = str(tenant["_id"])
    org_id = tenant["organization_id"]

    public_dir = tmp_path / "uploads"
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(public_dir))
    legacy_file = public_dir / "receipt" / "old-receipt.pdf"
    legacy_file.parent.mkdir(parents=True)
    legacy_file.write_bytes(b"Legacy receipt")
    legacy = await db.documents.insert_one({
        "name": "Old tenant receipt",
        "filename": legacy_file.name,
        "entity_type": "receipt",
        "entity_id": "self",
        "organization_id": None,
        "uploaded_by": str(tenant_user["_id"]),
        "content_type": "application/pdf",
        "created_at": datetime.now(timezone.utc),
    })

    try:
        new_file = {"file": ("identification.pdf", b"%PDF-1.4 test identification", "application/pdf")}
        upload = await client.post(
            "/api/v1/documents/upload",
            files=new_file,
            data={"entity_type": "kyc", "entity_id": "self"},
            headers=headers["tenant_a"],
        )
        assert upload.status_code == 200, upload.text
        submitted = upload.json()["data"]
        doc_id = submitted["id"]
        download_path = f"/api/v1/documents/{doc_id}/download"
        assert submitted["url"] == download_path
        assert submitted["entity_id"] == tenant_id
        assert submitted["tenant_id"] == tenant_id
        assert submitted["organization_id"] == org_id
        assert submitted["uploaded_by_role"] == "tenant"
        assert submitted["original_filename"] == "identification.pdf"
        assert (tmp_path / "uploads_private" / submitted["filename"]).exists()
        assert not (public_dir / "kyc" / submitted["filename"]).exists()

        for role in ("owner_a", "tenant_a"):
            response = await client.get("/api/v1/documents", headers=headers[role])
            assert response.status_code == 200
            listed = {item["id"]: item for item in response.json()["data"]}
            assert listed[doc_id]["tenant_name"] == tenant["full_name"]
            assert listed[str(legacy.inserted_id)]["tenant_id"] == tenant_id
            assert listed[str(legacy.inserted_id)]["uploaded_by_role"] == "tenant"
            download = await client.get(download_path, headers=headers[role])
            assert download.status_code == 200
            assert download.content == new_file["file"][1]
            assert download.headers["cache-control"] == "private, no-store"

        for role in ("owner_b", "tenant_b"):
            response = await client.get("/api/v1/documents", headers=headers[role])
            assert doc_id not in {item["id"] for item in response.json()["data"]}
            assert (await client.get(download_path, headers=headers[role])).status_code == 404
            assert (await client.delete(f"/api/v1/documents/{doc_id}", headers=headers[role])).status_code == 404

        invoice = await db.rent_invoices.find_one({"tenant_id": tenant_id, "organization_id": org_id})
        invoice_id = str(invoice["_id"])
        proof = await client.post(
            "/api/v1/documents/upload",
            files=new_file,
            data={"entity_type": "payment", "entity_id": invoice_id},
            headers=headers["tenant_a"],
        )
        assert proof.status_code == 200, proof.text
        assert proof.json()["data"]["entity_id"] == invoice_id
        assert (await client.get(proof.json()["data"]["url"], headers=headers["owner_a"])).status_code == 200
        assert (await client.post(
            "/api/v1/documents/upload",
            files=new_file,
            data={"entity_type": "payment", "entity_id": invoice_id},
            headers=headers["tenant_b"],
        )).status_code == 404
    finally:
        await db.documents.delete_many({
            "uploaded_by": str(tenant_user["_id"]),
            "$or": [{"_id": legacy.inserted_id}, {"filename": {"$in": [file.name for file in (tmp_path / "uploads_private").glob("*")]}}],
        })
