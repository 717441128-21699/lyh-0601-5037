from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field
from app.utils.enums import (
    LivestockBreed, LivestockStatus, FeedType, HealthCheckResult,
    AlertUrgency, AlertStatus, VaccineRequestStatus,
    SlaughterPredictionStatus, RestockPlanStatus, UserRole,
    NotificationType, FeedingInstructionStatus,
)


class UserCreate(BaseModel):
    name: str
    role: UserRole
    phone: Optional[str] = None
    specialties: Optional[str] = None


class UserOut(BaseModel):
    id: int
    name: str
    role: UserRole
    phone: Optional[str] = None
    specialties: Optional[str] = None

    class Config:
        from_attributes = True


class LivestockCreate(BaseModel):
    ear_tag: str
    breed: LivestockBreed
    birth_date: datetime
    weight: float = 0.0
    status: LivestockStatus = LivestockStatus.ACTIVE
    pen_number: Optional[str] = None


class LivestockOut(BaseModel):
    id: int
    ear_tag: str
    breed: LivestockBreed
    birth_date: datetime
    weight: float
    status: LivestockStatus
    pen_number: Optional[str] = None
    age_days: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class FeedInventoryCreate(BaseModel):
    feed_type: FeedType
    name: str
    stock_kg: float = 0.0
    safety_stock_kg: float = 100.0
    unit_price: float = 0.0


class FeedInventoryOut(BaseModel):
    id: int
    feed_type: FeedType
    name: str
    stock_kg: float
    safety_stock_kg: float
    unit_price: float
    updated_at: datetime

    class Config:
        from_attributes = True


class VaccineInventoryCreate(BaseModel):
    name: str
    applicable_breed: LivestockBreed
    stock_doses: int = 0
    safety_stock_doses: int = 50
    unit_price: float = 0.0


class VaccineInventoryOut(BaseModel):
    id: int
    name: str
    applicable_breed: LivestockBreed
    stock_doses: int
    safety_stock_doses: int
    is_locked: bool
    unit_price: float
    updated_at: datetime

    class Config:
        from_attributes = True


class FeedingPlanCreate(BaseModel):
    breed: LivestockBreed
    age_days_min: int
    age_days_max: int
    weight_min: float
    weight_max: float
    daily_roughage_kg: float = 0.0
    daily_concentrate_kg: float = 0.0
    daily_mineral_kg: float = 0.0
    daily_premix_kg: float = 0.0
    notes: Optional[str] = None


class FeedingPlanOut(BaseModel):
    id: int
    breed: LivestockBreed
    age_days_min: int
    age_days_max: int
    weight_min: float
    weight_max: float
    daily_roughage_kg: float
    daily_concentrate_kg: float
    daily_mineral_kg: float
    daily_premix_kg: float
    notes: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class FeedingInstructionCreate(BaseModel):
    livestock_id: int
    feed_id: int
    quantity_kg: float
    scheduled_time: datetime


class FeedingInstructionOut(BaseModel):
    id: int
    livestock_id: int
    feed_id: int
    quantity_kg: float
    scheduled_time: datetime
    status: FeedingInstructionStatus
    plan_id: Optional[int] = None
    created_at: datetime
    executed_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class GenerateFeedingInstructionRequest(BaseModel):
    livestock_id: int


class HealthRecordCreate(BaseModel):
    livestock_id: int
    vet_id: int
    temperature: Optional[float] = None
    heart_rate: Optional[int] = None
    respiratory_rate: Optional[int] = None
    weight_at_check: Optional[float] = None
    result: HealthCheckResult
    symptoms: Optional[str] = None
    diagnosis: Optional[str] = None
    treatment: Optional[str] = None
    notes: Optional[str] = None


class HealthRecordOut(BaseModel):
    id: int
    livestock_id: int
    vet_id: int
    check_date: datetime
    temperature: Optional[float] = None
    heart_rate: Optional[int] = None
    respiratory_rate: Optional[int] = None
    weight_at_check: Optional[float] = None
    result: HealthCheckResult
    symptoms: Optional[str] = None
    diagnosis: Optional[str] = None
    treatment: Optional[str] = None
    notes: Optional[str] = None

    class Config:
        from_attributes = True


class HealthRecordDetailOut(HealthRecordOut):
    previous_records: List[HealthRecordOut] = []
    vaccination_history: List["VaccinationRecordOut"] = []


class HealthAlertOut(BaseModel):
    id: int
    health_record_id: int
    livestock_id: int
    urgency: AlertUrgency
    status: AlertStatus
    alert_type: str
    description: Optional[str] = None
    assigned_vet_id: Optional[int] = None
    escalated_to_id: Optional[int] = None
    escalated_at: Optional[datetime] = None
    created_at: datetime
    resolved_at: Optional[datetime] = None
    timeout_hours: int

    class Config:
        from_attributes = True


class VaccinationRecordCreate(BaseModel):
    livestock_id: int
    vaccine_id: int
    vet_id: int
    dose_number: int = 1
    next_vaccination_date: Optional[datetime] = None
    batch_number: Optional[str] = None


class VaccinationRecordOut(BaseModel):
    id: int
    livestock_id: int
    vaccine_id: int
    vet_id: int
    vaccination_date: datetime
    dose_number: int
    next_vaccination_date: Optional[datetime] = None
    batch_number: Optional[str] = None

    class Config:
        from_attributes = True


class VaccineRestockRequestCreate(BaseModel):
    vaccine_id: int
    requested_doses: int
    requested_by: Optional[int] = None
    notes: Optional[str] = None


class VaccineRestockRequestOut(BaseModel):
    id: int
    vaccine_id: int
    requested_doses: int
    status: VaccineRequestStatus
    requested_by: Optional[int] = None
    approved_by: Optional[int] = None
    approved_at: Optional[datetime] = None
    created_at: datetime
    notes: Optional[str] = None

    class Config:
        from_attributes = True


class VaccineRestockApprove(BaseModel):
    approved_by: int
    action: str = Field(..., pattern="^(approve|reject)$")


class GrowthRecordCreate(BaseModel):
    livestock_id: int
    weight: float
    daily_gain: Optional[float] = None
    feed_conversion_ratio: Optional[float] = None
    notes: Optional[str] = None


class GrowthRecordOut(BaseModel):
    id: int
    livestock_id: int
    recorded_date: datetime
    weight: float
    daily_gain: Optional[float] = None
    feed_conversion_ratio: Optional[float] = None
    notes: Optional[str] = None

    class Config:
        from_attributes = True


class SlaughterPredictionOut(BaseModel):
    id: int
    livestock_id: int
    predicted_date: datetime
    predicted_weight: float
    confidence: float
    status: SlaughterPredictionStatus
    calculation_date: datetime
    calculated_at: datetime

    class Config:
        from_attributes = True


class MarketOrderCreate(BaseModel):
    breed: LivestockBreed
    required_quantity: int
    required_by_date: datetime


class MarketOrderOut(BaseModel):
    id: int
    breed: LivestockBreed
    required_quantity: int
    required_by_date: datetime
    fulfilled_quantity: int
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class RestockPlanOut(BaseModel):
    id: int
    breed: LivestockBreed
    quantity: int
    reason: Optional[str] = None
    status: RestockPlanStatus
    target_date: datetime
    market_order_id: Optional[int] = None
    created_at: datetime
    approved_by: Optional[int] = None
    approved_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class NotificationOut(BaseModel):
    id: int
    user_id: int
    type: NotificationType
    title: str
    content: str
    is_read: bool
    related_id: Optional[int] = None
    created_at: datetime

    class Config:
        from_attributes = True


class AlertResolveRequest(BaseModel):
    resolution_notes: Optional[str] = None


class AlertEscalateCheckResult(BaseModel):
    escalated_count: int
    details: List[HealthAlertOut]
