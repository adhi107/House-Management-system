from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from app.schemas.auth import (
    UserLogin, UserCreate, TokenResponse, RefreshTokenRequest,
    ChangePassword
)
from app.schemas.base import BaseResponse
from app.database.connection import get_db
from app.core.security import (
    hash_password, verify_password, create_access_token,
    create_refresh_token, decode_token, normalize_login_id, password_policy_error
)
from app.api.dependencies.auth import get_authenticated_user
from app.services.branding import resident_brand
from app.utils.helpers import utcnow
from app.models.enums import UserRole, OrganizationStatus
from bson import ObjectId
import secrets

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _issue_session(user: dict) -> TokenResponse:
    user_id = str(user["_id"])
    claims = {
        "sub": user_id,
        "role": user["role"],
        "organization_id": user.get("organization_id"),
        "password_version": user.get("password_version"),
    }
    return TokenResponse(
        access_token=create_access_token(claims),
        refresh_token=create_refresh_token(claims),
        user_id=user_id,
        role=user["role"],
        full_name=user["full_name"],
        email=user["email"],
        must_change_password=user.get("must_change_password", False),
    )


@router.post("/login", response_model=TokenResponse)
async def login(data: UserLogin, db=Depends(get_db)):
    identifier = normalize_login_id(data.email)
    field = "email" if "@" in identifier else "username"
    user = await db.users.find_one({field: identifier})
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    pwd_hash = user.get("hashed_password") or user.get("password_hash")
    if not pwd_hash or not verify_password(data.password, pwd_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if not user.get("is_active", True):
        raise HTTPException(status_code=403, detail="Account is disabled")

    user_id = str(user["_id"])
    org_id = user.get("organization_id")
    if not org_id and user.get("role") == UserRole.OWNER:
        org = await db.organizations.find_one({"owner_user_id": user_id})
        if org:
            org_id = str(org["_id"])
            await db.users.update_one({"_id": user["_id"]}, {"$set": {"organization_id": org_id}})
            user["organization_id"] = org_id

    session = _issue_session(user)
    result = await db.users.update_one(
        {"_id": user["_id"], "password_version": user.get("password_version"), "is_active": {"$ne": False}},
        {"$set": {"refresh_token": session.refresh_token, "last_login": utcnow()}},
    )
    if not result.matched_count:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return session


@router.post("/register", response_model=TokenResponse)
async def register(data: UserCreate, db=Depends(get_db)):
    if data.role != UserRole.OWNER:
        raise HTTPException(status_code=403, detail="This role must be provisioned by an administrator")
    existing = await db.users.find_one({"email": data.email.lower().strip()})
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    user_id = ObjectId()
    org_id = None

    # If registering as OWNER, auto-create a starter organization
    if data.role == UserRole.OWNER:
        org_id = ObjectId()
        org_doc = {
            "_id": org_id,
            "name": f"{data.full_name}'s Properties",
            "organization_code": f"ORG-{secrets.token_hex(3).upper()}",
            "owner_user_id": str(user_id),
            "contact_details": {"email": data.email.lower().strip(), "phone": data.phone},
            "status": OrganizationStatus.ACTIVE,
            "plan": "starter",
            "settings": {"allow_tenant_portal": True, "rent_grace_period_days": 5},
            "created_at": utcnow(),
            "updated_at": utcnow(),
        }
        await db.organizations.insert_one(org_doc)

    user_doc = {
        "_id": user_id,
        "email": data.email.lower().strip(),
        "hashed_password": hash_password(data.password),
        "full_name": data.full_name,
        "phone": data.phone,
        "role": data.role,
        "organization_id": str(org_id) if org_id else None,
        "is_active": True,
        "profile_photo": None,
        "created_at": utcnow(),
        "updated_at": utcnow(),
    }
    await db.users.insert_one(user_doc)

    token_claims = {
        "sub": str(user_id),
        "role": data.role,
        "organization_id": str(org_id) if org_id else None,
    }
    access_token = create_access_token(token_claims)
    refresh_token = create_refresh_token(token_claims)
    await db.users.update_one({"_id": user_id}, {"$set": {"refresh_token": refresh_token}})

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user_id=str(user_id),
        role=data.role,
        full_name=data.full_name,
        email=data.email.lower().strip(),
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(data: RefreshTokenRequest, db=Depends(get_db)):
    payload = decode_token(data.refresh_token)
    if not payload or payload.get("type") != "refresh":
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    user_id = payload.get("sub")
    if not ObjectId.is_valid(user_id):
        raise HTTPException(status_code=401, detail="Invalid token")

    account = {
        "_id": ObjectId(user_id),
        "refresh_token": data.refresh_token,
        "password_version": payload.get("password_version"),
        "is_active": {"$ne": False},
    }
    user = await db.users.find_one(account)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or revoked refresh token")

    session = _issue_session(user)
    result = await db.users.update_one(account, {"$set": {"refresh_token": session.refresh_token}})
    if not result.matched_count:
        raise HTTPException(status_code=401, detail="Invalid or revoked refresh token")
    return session


@router.post("/logout", response_model=BaseResponse)
async def logout(current_user=Depends(get_authenticated_user), db=Depends(get_db)):
    await db.users.update_one(
        {"_id": ObjectId(current_user["_id"])},
        {"$unset": {"refresh_token": ""}}
    )
    return BaseResponse(message="Logged out successfully")


@router.get("/portal-brand")
async def get_portal_brand(
    response: Response,
    invite: str = Query(min_length=32, max_length=32, pattern=r"^[A-Za-z0-9_-]+$"),
    db=Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    tenant = await db.tenants.find_one({"portal_link_key": invite}, {"organization_id": 1, "user_id": 1})
    if not tenant or not tenant.get("user_id") or not ObjectId.is_valid(tenant.get("organization_id")):
        raise HTTPException(status_code=404, detail="Sign-in link not found")

    organization = await db.organizations.find_one({
        "_id": ObjectId(tenant["organization_id"]),
        "status": OrganizationStatus.ACTIVE,
    }, {"name": 1, "logo_image": 1})
    if not organization:
        raise HTTPException(status_code=404, detail="Sign-in link not found")

    return await resident_brand(db, organization, str(tenant["_id"]))


@router.get("/owner-portal-brand")
async def get_owner_portal_brand(
    response: Response,
    invite: str = Query(min_length=32, max_length=32, pattern=r"^[A-Za-z0-9_-]+$"),
    db=Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    owner = await db.users.find_one(
        {"portal_link_key": invite, "role": UserRole.OWNER, "is_active": {"$ne": False}},
        {"full_name": 1, "logo_image": 1},
    )
    if not owner:
        raise HTTPException(
            status_code=404,
            detail="Sign-in link not found",
            headers={"Cache-Control": "no-store"},
        )

    return {"name": owner["full_name"], "logo_image": owner.get("logo_image")}


@router.get("/me")
async def get_me(current_user=Depends(get_authenticated_user), db=Depends(get_db)):
    res = {
        "id": current_user["_id"],
        "email": current_user["email"],
        "full_name": current_user["full_name"],
        "phone": current_user.get("phone"),
        "role": current_user["role"],
        "profile_photo": current_user.get("profile_photo"),
        "is_active": current_user.get("is_active", True),
        "must_change_password": current_user.get("must_change_password", False),
        "organization_id": current_user.get("organization_id"),
        "created_at": str(current_user.get("created_at", "")),
    }

    if current_user.get("organization_id"):
        try:
            org = await db.organizations.find_one({"_id": ObjectId(current_user["organization_id"])})
            if org:
                res["organization_name"] = org.get("name")
                res["organization_code"] = org.get("organization_code")
                res["organization_status"] = org.get("status")
                if current_user["role"] == UserRole.TENANT:
                    tenant = await db.tenants.find_one(
                        {"organization_id": current_user["organization_id"], "user_id": current_user["id"]},
                        {"_id": 1},
                    )
                    if tenant:
                        res["portal_brand"] = await resident_brand(db, org, str(tenant["_id"]))
        except Exception:
            pass

    return res


@router.post("/change-password", response_model=BaseResponse)
async def change_password(
    data: ChangePassword,
    current_user=Depends(get_authenticated_user),
    db=Depends(get_db),
):
    pwd_hash = current_user.get("hashed_password") or current_user.get("password_hash")
    if not pwd_hash or not verify_password(data.current_password, pwd_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")

    password_error = password_policy_error(data.new_password)
    if password_error:
        raise HTTPException(status_code=422, detail=password_error)
    if verify_password(data.new_password, pwd_hash):
        raise HTTPException(status_code=400, detail="Choose a password different from your current password")

    password_version = secrets.token_hex(16)
    session = _issue_session({**current_user, "password_version": password_version, "must_change_password": False})
    result = await db.users.update_one(
        {
            "_id": ObjectId(current_user["_id"]),
            "password_version": current_user.get("password_version"),
            "is_active": {"$ne": False},
        },
        {"$set": {
            "hashed_password": hash_password(data.new_password),
            "password_version": password_version,
            "must_change_password": False,
            "refresh_token": session.refresh_token,
            "updated_at": utcnow(),
        }},
    )
    if not result.matched_count:
        raise HTTPException(status_code=409, detail="Your credentials changed. Sign in again.")
    return BaseResponse(message="Password changed successfully", data={
        "access_token": session.access_token,
        "refresh_token": session.refresh_token,
    })
