from app.schemas.branding import LogoImage
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, StrictBool
from typing import Annotated, Optional, List, Dict, Any
from app.models.enums import OrganizationStatus, OrganizationPlan


class ContactDetails(BaseModel):
    email: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    pincode: Optional[str] = None


WhatsAppAPIKey = Annotated[SecretStr, Field(min_length=1, max_length=512)]


DeliveryTime = Annotated[str, Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")]


class RentReminderRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool = True
    delivery_time: DeliveryTime | None = None


class RentReminderWithOffset(RentReminderRule):
    days: int = Field(strict=True, ge=1, le=365)


class WhatsAppRentNotifications(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delivery_time: DeliveryTime = "09:00"
    upcoming: RentReminderWithOffset = Field(default_factory=lambda: RentReminderWithOffset(days=3))
    due_today: RentReminderRule = Field(default_factory=RentReminderRule)
    overdue: RentReminderWithOffset = Field(default_factory=lambda: RentReminderWithOffset(days=2))
    follow_up: RentReminderWithOffset = Field(default_factory=lambda: RentReminderWithOffset(days=5))
    payment_confirmation: StrictBool = True

    def reminder_rules(self):
        return (
            ("upcoming", self.upcoming, -self.upcoming.days),
            ("due_today", self.due_today, 0),
            ("overdue", self.overdue, self.overdue.days),
            ("follow_up", self.follow_up, self.follow_up.days),
        )


class OrganizationCreateSettings(BaseModel):
    feature_whatsapp: StrictBool = False
    whatsapp_rent_notifications: Optional[WhatsAppRentNotifications] = None


class OrganizationCreate(BaseModel):
    logo_image: Optional[LogoImage] = None
    name: str = Field(..., min_length=2, max_length=100)
    organization_code: str = Field(..., min_length=2, max_length=20)
    contact_details: Optional[ContactDetails] = None
    plan: OrganizationPlan = OrganizationPlan.STARTER
    owner_name: Optional[str] = None
    owner_email: Optional[EmailStr] = None
    owner_phone: Optional[str] = None
    owner_password: Optional[str] = None
    settings: OrganizationCreateSettings = Field(default_factory=OrganizationCreateSettings)
    whatsapp_api_key: WhatsAppAPIKey | None = Field(default=None, exclude=True)
    whatsapp_external_tenant_id: str | None = Field(default=None, min_length=1, max_length=100, exclude=True)


class OrganizationUpdate(BaseModel):
    logo_image: Optional[LogoImage] = None
    name: Optional[str] = None
    contact_details: Optional[ContactDetails] = None
    plan: Optional[OrganizationPlan] = None
    settings: Optional[Dict[str, Any]] = None
    whatsapp_api_key: WhatsAppAPIKey | None = Field(default=None, exclude=True)
    whatsapp_external_tenant_id: str | None = Field(default=None, min_length=1, max_length=100, exclude=True)


class OrganizationStatusUpdate(BaseModel):
    status: OrganizationStatus
    reason: Optional[str] = None


class OwnerCreate(BaseModel):
    logo_image: Optional[LogoImage] = None
    full_name: str = Field(..., min_length=2, max_length=100)
    email: EmailStr
    phone: str
    password: str = Field(..., min_length=8)
    organization_id: str


class OwnerPasswordReset(BaseModel):
    new_password: str = Field(..., min_length=8)


class OwnerUpdate(BaseModel):
    logo_image: Optional[LogoImage] = None
    full_name: Optional[str] = None
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    organization_id: Optional[str] = None
    is_active: Optional[bool] = None


class PlatformSettingsUpdate(BaseModel):
    allow_self_registration: Optional[bool] = None
    maintenance_mode: Optional[bool] = None
    max_buildings_per_org: Optional[int] = None
    support_email: Optional[str] = None
    platform_announcement: Optional[str] = None
