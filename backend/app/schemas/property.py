from app.schemas.branding import LogoImage
from app.schemas.unit import UnitLayout
from typing import Literal, Optional, List
import re
from pydantic import BaseModel, Field, field_validator, model_validator
from datetime import datetime


PropertyType = Literal["apartment", "villa", "independent", "commercial", "pg", "hostel", "co_living", "gated", "other"]


class PropertyBookingContact(BaseModel):
    booking_contact_phone: Optional[str] = None

    @field_validator("booking_contact_phone")
    @classmethod
    def validate_booking_contact(cls, value):
        if value is None or not value.strip():
            return None
        value = value.strip()
        if not re.fullmatch(r"\+?[0-9(). -]{10,30}", value) or not 10 <= len(re.sub(r"[^0-9]", "", value)) <= 15:
            raise ValueError("Enter a phone number with 10 to 15 digits")
        return value


WhatsAppPreference = Literal["inherit", "disabled"]


class PropertyCreate(PropertyBookingContact):
    whatsapp_enabled: Optional[bool] = None
    whatsapp_preference: Optional[WhatsAppPreference] = None
    property_type: PropertyType = "apartment"
    logo_image: Optional[LogoImage] = None
    name: str = Field(min_length=2, max_length=100)
    address: str = Field(min_length=5, max_length=500)
    city: str
    state: str
    pincode: str
    description: Optional[str] = None
    total_floors: int = Field(ge=1, le=100)
    image: Optional[str] = None
    first_floor: Literal[0, 1] = 1
    inventory: list[UnitLayout] = Field(default_factory=list, max_length=1200)

    @model_validator(mode="after")
    def validate_inventory(self):
        used_numbers = set()
        for room in self.inventory:
            if not self.first_floor <= room.floor_number < self.first_floor + self.total_floors:
                raise ValueError(f"Room {room.unit_number} is outside the building floors")
            numbers = {room.unit_number.casefold()}
            if room.sharing_capacity:
                numbers.update(f"{room.unit_number}/B{i}".casefold() for i in range(1, room.sharing_capacity + 1))
            if numbers & used_numbers:
                raise ValueError(f"Room or unit number {room.unit_number} is used more than once")
            used_numbers.update(numbers)
        return self


class PropertyUpdate(PropertyBookingContact):
    whatsapp_enabled: Optional[bool] = None
    whatsapp_preference: Optional[WhatsAppPreference] = None
    property_type: Optional[PropertyType] = None
    logo_image: Optional[LogoImage] = None
    name: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    pincode: Optional[str] = None
    description: Optional[str] = None
    total_floors: Optional[int] = None
    image: Optional[str] = None


class PropertyResponse(PropertyBookingContact):
    whatsapp_enabled: bool = False
    whatsapp_preference: str = "inherit"
    org_whatsapp_enabled: bool = False
    property_type: PropertyType = "apartment"
    id: str
    name: str
    address: str
    city: str
    state: str
    pincode: str
    description: Optional[str] = None
    total_floors: int
    image: Optional[str] = None
    total_units: int = 0
    occupied_units: int = 0
    vacant_units: int = 0
    monthly_rent: float = 0.0
    occupancy_rate: float = 0.0
    organization_id: Optional[str] = None
    owner_id: Optional[str] = None
    created_at: str


class FloorSummary(BaseModel):
    floor_number: int
    total_units: int = 0
    occupied_units: int = 0
    vacant_units: int = 0
    units: List[dict] = []


class PropertyDetailResponse(PropertyResponse):
    floors: List[FloorSummary] = []
