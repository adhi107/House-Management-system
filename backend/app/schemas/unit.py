from datetime import date
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator
from app.models.enums import UnitStatus


class UnitCharges(BaseModel):
    monthly_rent: float = Field(ge=0, allow_inf_nan=False)
    maintenance_charge: float = Field(default=0, ge=0, allow_inf_nan=False)
    security_deposit: float = Field(default=0, ge=0, allow_inf_nan=False)


class UnitLayout(UnitCharges):
    unit_number: str = Field(min_length=1, max_length=20)
    floor_number: int = Field(ge=0, le=100)
    unit_type: str = Field(min_length=1, max_length=80)
    area_sqft: Optional[float] = None
    sharing_capacity: Optional[int] = Field(default=None, ge=1, le=5)
    bed_pricing: Optional[list[UnitCharges]] = None
    description: Optional[str] = None

    @field_validator("unit_number", mode="before")
    @classmethod
    def trim_unit_number(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_bed_prices(self):
        if self.bed_pricing is not None and (
            self.sharing_capacity is None or len(self.bed_pricing) != self.sharing_capacity
        ):
            raise ValueError("Enter pricing for each bed in the room")
        return self


class UnitCreate(UnitLayout):
    property_id: str


class UnitUpdate(BaseModel):
    unit_number: Optional[str] = None
    floor_number: Optional[int] = Field(default=None, ge=0, le=100)
    unit_type: Optional[str] = None
    area_sqft: Optional[float] = None
    monthly_rent: Optional[float] = None
    maintenance_charge: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    security_deposit: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    status: Optional[UnitStatus] = None
    description: Optional[str] = None


class MoveOutNoticeUpdate(BaseModel):
    planned_vacate_date: date | None
    tenant_assignment_id: str | None = None
    tenant_id: str | None = None

    @field_validator("planned_vacate_date", mode="before")
    @classmethod
    def validate_calendar_date(cls, value):
        if value is None:
            return None
        if isinstance(value, str):
            try:
                parsed = date.fromisoformat(value)
                if parsed.isoformat() == value:
                    return parsed
            except ValueError:
                pass
        raise ValueError("Enter a valid date in YYYY-MM-DD format")


class UnitResponse(BaseModel):
    id: str
    property_id: str
    property_name: Optional[str] = None
    unit_number: str
    floor_number: int
    unit_type: str
    area_sqft: Optional[float]
    monthly_rent: float
    maintenance_charge: float
    security_deposit: float
    status: str
    description: Optional[str]
    tenant_id: Optional[str] = None
    tenant_name: Optional[str] = None
    tenant_assignment_id: Optional[str] = None
    planned_vacate_date: Optional[str] = None
    days_until_vacate: Optional[int] = None
    available_on: Optional[str] = None
    rent_due_date: Optional[str] = None
    created_at: str
