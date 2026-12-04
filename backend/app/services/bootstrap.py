from asyncio import to_thread
from dataclasses import dataclass, field

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.config.settings import Settings
from app.core.security import hash_password, password_policy_error
from app.models.enums import OrganizationPlan, OrganizationStatus, UserRole
from app.utils.helpers import utcnow


@dataclass(frozen=True)
class BootstrapAccount:
    username: str
    role: UserRole
    full_name: str
    email: str
    password: str = field(repr=False)


def configured_bootstrap_accounts(config: Settings) -> list[BootstrapAccount]:
    if not config.BOOTSTRAP_ACCOUNTS:
        return []

    allow_demo = config.APP_ENV.strip().lower() in {"development", "test"}
    accounts = []
    for username, role, full_name in (
        ("superadmin", UserRole.SUPER_ADMIN, "Platform Administrator"),
        ("owner", UserRole.OWNER, "Property Owner"),
        ("tenant", UserRole.TENANT, "Tenant"),
    ):
        prefix = f"BOOTSTRAP_{username.upper()}"
        secret = getattr(config, f"{prefix}_PASSWORD")
        password = secret.get_secret_value() if secret is not None else ""
        if allow_demo and password in ("", "12345"):
            password = "12345"
        elif not password:
            raise RuntimeError(f"{prefix}_PASSWORD is required when startup provisioning is enabled")
        elif error := password_policy_error(password):
            raise RuntimeError(f"{prefix}_PASSWORD: {error}")

        email = getattr(config, f"{prefix}_EMAIL").lower()
        accounts.append(BootstrapAccount(username, role, full_name, email, password))

    if len({account.email for account in accounts}) != len(accounts):
        raise RuntimeError("Startup account email addresses must be unique")

    return accounts


async def _existing_account(users, account: BootstrapAccount) -> dict | None:
    matches = await users.find({
        "$or": [{"username": account.username}, {"email": account.email}],
    }).to_list(2)
    if not matches:
        return None

    user = matches[0]
    if (
        len(matches) != 1
        or user.get("role") != account.role
        or user.get("email") != account.email
        or user.get("username") not in (None, "", account.username)
    ):
        raise RuntimeError(f"Startup account {account.username} conflicts with an existing user")

    return user


async def _ensure_account(users, account: BootstrapAccount, existing: dict | None) -> dict:
    if not existing:
        now = utcnow()
        record = {
            "_id": ObjectId(),
            "username": account.username,
            "email": account.email,
            "role": account.role,
            "full_name": account.full_name,
            "hashed_password": await to_thread(hash_password, account.password),
            "is_active": True,
            "created_at": now,
            "updated_at": now,
        }
        try:
            await users.insert_one(record)
            return record
        except DuplicateKeyError:
            existing = await _existing_account(users, account)
            if not existing:
                raise

    if not existing.get("username"):
        result = await users.update_one(
            {
                "_id": existing["_id"],
                "role": account.role,
                "email": account.email,
                "username": {"$in": [None, "", account.username]},
            },
            {"$set": {"username": account.username}},
        )
        if not result.matched_count:
            raise RuntimeError(f"Startup account {account.username} changed during provisioning")
        existing["username"] = account.username

    return existing


async def _attach_organization(db, user: dict, organization_id: str) -> None:
    if user.get("organization_id") == organization_id:
        return

    result = await db.users.update_one(
        {"_id": user["_id"], "organization_id": {"$in": [None, "", organization_id]}},
        {"$set": {"organization_id": organization_id}},
    )
    if not result.matched_count:
        raise RuntimeError(f"The organization for {user['username']} changed during provisioning")


async def _owner_organization(db, owner: dict) -> str:
    owner_id = str(owner["_id"])
    linked_id = owner.get("organization_id")
    if linked_id:
        if not ObjectId.is_valid(linked_id) or not await db.organizations.find_one({"_id": ObjectId(linked_id)}, {"_id": 1}):
            raise RuntimeError("The existing owner account points to a missing organization")
        return str(linked_id)

    organization = await db.organizations.find_one({"owner_user_id": owner_id})
    if not organization:
        now = utcnow()
        organization_code = f"START-{owner_id[-12:].upper()}"
        selector = {"organization_code": organization_code, "owner_user_id": owner_id}
        try:
            organization = await db.organizations.find_one_and_update(
                selector,
                {"$setOnInsert": {
                    "name": "Starter Organization",
                    "contact_details": {"email": owner["email"]},
                    "status": OrganizationStatus.ACTIVE,
                    "plan": OrganizationPlan.STARTER,
                    "settings": {"allow_tenant_portal": True, "rent_grace_period_days": 5},
                    "created_at": now,
                    "updated_at": now,
                }},
                upsert=True,
                return_document=ReturnDocument.AFTER,
            )
        except DuplicateKeyError:
            organization = await db.organizations.find_one(selector)
            if not organization:
                raise RuntimeError("The starter organization code is already in use") from None

    organization_id = str(organization["_id"])
    await _attach_organization(db, owner, organization_id)
    return organization_id


async def _ensure_tenant_profile(db, tenant: dict, owner: dict, owner_org_id: str) -> None:
    user_id = str(tenant["_id"])
    existing = await db.tenants.find_one({"user_id": user_id})
    profile_org = existing.get("organization_id") if existing else None
    user_org = tenant.get("organization_id")
    if profile_org and user_org and profile_org != user_org:
        raise RuntimeError("The existing tenant account and profile point to different organizations")

    organization_id = user_org or profile_org or owner_org_id
    if not ObjectId.is_valid(organization_id):
        raise RuntimeError("The existing tenant account points to a missing organization")
    organization = await db.organizations.find_one({"_id": ObjectId(organization_id)}, {"owner_user_id": 1})
    if not organization:
        raise RuntimeError("The existing tenant account points to a missing organization")

    await _attach_organization(db, tenant, organization_id)

    if existing:
        if not profile_org:
            await db.tenants.update_one(
                {"_id": existing["_id"], "organization_id": {"$in": [None, ""]}},
                {"$set": {"organization_id": organization_id}},
            )
        return

    organization_owner_id = organization.get("owner_user_id")
    if not organization_owner_id and organization_id == owner_org_id:
        organization_owner_id = str(owner["_id"])

    profile = await db.tenants.find_one_and_update(
        {"_id": tenant["_id"]},
        {"$setOnInsert": {
            "user_id": user_id,
            "organization_id": organization_id,
            "owner_id": organization_owner_id,
            "full_name": tenant["full_name"],
            "email": tenant["email"],
            "phone": tenant.get("phone") or "",
            "is_active": True,
            "has_portal_access": True,
            "created_at": utcnow(),
        }},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    if profile.get("user_id") != user_id or profile.get("organization_id") != organization_id:
        raise RuntimeError("The starter tenant profile conflicts with an existing profile")


async def bootstrap_accounts(db, accounts: list[BootstrapAccount]) -> None:
    # Confirm each selected identity before making changes. Unique indexes protect concurrent starts.
    existing = [await _existing_account(db.users, account) for account in accounts]
    await db.users.create_index("email", unique=True)
    await db.users.create_index("username", unique=True, sparse=True)
    await db.organizations.create_index("organization_code", unique=True)

    provisioned = {
        account.role: await _ensure_account(db.users, account, user)
        for account, user in zip(accounts, existing)
    }
    owner = provisioned[UserRole.OWNER]
    organization_id = await _owner_organization(db, owner)
    await _ensure_tenant_profile(db, provisioned[UserRole.TENANT], owner, organization_id)
