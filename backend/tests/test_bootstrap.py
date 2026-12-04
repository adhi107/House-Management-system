from asyncio import gather
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import SecretStr

from app.config.settings import Settings, settings
from app.core.security import hash_password
from app.main import app
from app.models.enums import UserRole
from app.services.bootstrap import bootstrap_accounts, configured_bootstrap_accounts


@pytest.fixture
async def bootstrap_db():
    client = AsyncIOMotorClient(settings.MONGODB_URL, serverSelectionTimeoutMS=3000)
    name = f"propertyhub_bootstrap_test_{uuid4().hex}"
    try:
        yield client[name]
    finally:
        await client.drop_database(name)
        client.close()


def enable_development_bootstrap(monkeypatch):
    monkeypatch.setattr(settings, "BOOTSTRAP_ACCOUNTS", True)
    monkeypatch.setattr(settings, "APP_ENV", "test")
    for username in ("SUPERADMIN", "OWNER", "TENANT"):
        monkeypatch.setattr(settings, f"BOOTSTRAP_{username}_PASSWORD", None)
        monkeypatch.setattr(settings, f"BOOTSTRAP_{username}_EMAIL", f"{username.lower()}@propertyhub.dev")


async def test_startup_creates_working_logins_and_preserves_existing_data(bootstrap_db, tmp_path, monkeypatch):
    enable_development_bootstrap(monkeypatch)
    monkeypatch.setattr(settings, "MONGODB_DATABASE", bootstrap_db.name)
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))

    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app), AsyncClient(transport=transport, base_url="http://test") as client:
        for username, role, route in (
            ("superadmin", UserRole.SUPER_ADMIN, "/api/v1/super-admin/dashboard"),
            ("owner", UserRole.OWNER, "/api/v1/dashboard/summary"),
            ("tenant", UserRole.TENANT, "/api/v1/tenant-dashboard"),
        ):
            login = await client.post("/api/v1/auth/login", json={"email": username, "password": "12345"})
            assert login.status_code == 200, login.text
            session = login.json()
            assert session["role"] == role
            dashboard = await client.get(route, headers={"Authorization": f"Bearer {session['access_token']}"})
            assert dashboard.status_code == 200, dashboard.text

        owner = await bootstrap_db.users.find_one({"username": "owner"})
        tenant = await bootstrap_db.users.find_one({"username": "tenant"})
        organization = await bootstrap_db.organizations.find_one()
        profile = await bootstrap_db.tenants.find_one()
        assert owner["organization_id"] == tenant["organization_id"] == str(organization["_id"])
        assert organization["owner_user_id"] == str(owner["_id"])
        assert profile["user_id"] == str(tenant["_id"])
        assert profile["organization_id"] == owner["organization_id"]

    new_hash = hash_password("UpdatedOwnerPassword")
    await bootstrap_db.users.update_one(
        {"_id": owner["_id"]},
        {"$set": {"hashed_password": new_hash, "full_name": "Renamed Owner"}},
    )
    await bootstrap_db.organizations.update_one(
        {"_id": organization["_id"]},
        {"$set": {"name": "Renamed Organization"}},
    )

    async with app.router.lifespan_context(app):
        assert await bootstrap_db.users.count_documents({}) == 3
        assert await bootstrap_db.organizations.count_documents({}) == 1
        assert await bootstrap_db.tenants.count_documents({}) == 1
        current = await bootstrap_db.users.find_one({"_id": owner["_id"]})
        assert current["full_name"] == "Renamed Owner"
        assert current["hashed_password"] == new_hash
        assert (await bootstrap_db.organizations.find_one())["name"] == "Renamed Organization"


async def test_concurrent_bootstrap_runs_keep_one_set_of_records(bootstrap_db):
    config = Settings(
        _env_file=None,
        APP_ENV="test",
        BOOTSTRAP_ACCOUNTS=True,
        BOOTSTRAP_SUPERADMIN_PASSWORD="12345",
    )
    accounts = configured_bootstrap_accounts(config)
    await gather(*(bootstrap_accounts(bootstrap_db, accounts) for _ in range(2)))
    assert await bootstrap_db.users.count_documents({}) == 3
    assert await bootstrap_db.organizations.count_documents({}) == 1
    assert await bootstrap_db.tenants.count_documents({}) == 1


@pytest.mark.parametrize("configured_password, error", [
    (None, "BOOTSTRAP_SUPERADMIN_PASSWORD is required"),
    (SecretStr("12345"), "Enter a password with at least 8 characters"),
])
async def test_production_validates_passwords_before_opening_database(monkeypatch, configured_password, error):
    enable_development_bootstrap(monkeypatch)
    monkeypatch.setattr(settings, "APP_ENV", "production")
    monkeypatch.setattr(settings, "BOOTSTRAP_SUPERADMIN_PASSWORD", configured_password)

    async def unexpected_connection():
        pytest.fail("Bootstrap credentials should be validated before connecting to the database")

    monkeypatch.setattr("app.main.connect_db", unexpected_connection)
    with pytest.raises(RuntimeError, match=error):
        async with app.router.lifespan_context(app):
            pass
