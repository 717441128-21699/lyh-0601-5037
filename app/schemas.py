from datetime import datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from app.utils.enums import (
    LivestockBreed, LivestockStatus, FeedType, HealthCheckResult,
    AlertUrgency, AlertStatus, VaccineRequestStatus,
    SlaughterPredictionStatus, RestockPlanStatus, UserRole,
    NotificationType, FeedingInstructionStatus,
    FeedingPlanStatus, FeedingPlanChangeType, AlertTimelineAction,
    InventoryOperationType, TodoStatus, TodoCategory,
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


class FeedInventoryLogOut(BaseModel):
    id: int
    feed_id: int
    operation_type: InventoryOperationType
    quantity_kg: float
    before_stock_kg: float
    after_stock_kg: float
    reference_type: Optional[str] = None
    reference_id: Optional[int] = None
    operator_id: Optional[int] = None
    remark: Optional[str] = None
    created_at: datetime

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


class VaccineInventoryLogOut(BaseModel):
    id: int
    vaccine_id: int
    operation_type: InventoryOperationType
    quantity_doses: int
    before_stock_doses: int
    after_stock_doses: int
    locked: bool = False
    reference_type: Optional[str] = None
    reference_id: Optional[int] = None
    operator_id: Optional[int] = None
    remark: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class FeedingPlanCreate(BaseModel):
    name: Optional[str] = None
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
    created_by: Optional[int] = None


class FeedingPlanUpdate(BaseModel):
    name: Optional[str] = None
    age_days_min: Optional[int] = None
    age_days_max: Optional[int] = None
    weight_min: Optional[float] = None
    weight_max: Optional[float] = None
    daily_roughage_kg: Optional[float] = None
    daily_concentrate_kg: Optional[float] = None
    daily_mineral_kg: Optional[float] = None
    daily_premix_kg: Optional[float] = None
    notes: Optional[str] = None
    operator_id: Optional[int] = None


class FeedingPlanChangeOut(BaseModel):
    id: int
    plan_id: int
    change_type: FeedingPlanChangeType
    old_values: Optional[str] = None
    new_values: Optional[str] = None
    description: Optional[str] = None
    operator_id: Optional[int] = None
    created_at: datetime

    class Config:
        from_attributes = True


class FeedingPlanOut(BaseModel):
    id: int
    name: Optional[str] = None
    version: int
    status: FeedingPlanStatus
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
    created_by: Optional[int] = None
    updated_at: datetime

    class Config:
        from_attributes = True


class FeedingPlanDetailOut(FeedingPlanOut):
    changes: List[FeedingPlanChangeOut] = []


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
    plan_version: Optional[int] = None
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


class AlertTimelineOut(BaseModel):
    id: int
    alert_id: int
    action: AlertTimelineAction
    operator_id: Optional[int] = None
    from_vet_id: Optional[int] = None
    to_vet_id: Optional[int] = None
    details: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class HealthAlertOut(BaseModel):
    id: int
    health_record_id: Optional[int] = None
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


class HealthAlertDetailOut(HealthAlertOut):
    health_record: Optional[HealthRecordOut] = None
    timeline: List[AlertTimelineOut] = []


class AlertActionRequest(BaseModel):
    operator_id: int
    notes: Optional[str] = None


class AlertTransferRequest(BaseModel):
    from_vet_id: int
    to_vet_id: int
    operator_id: int
    reason: Optional[str] = None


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


class SlaughterSummaryItem(BaseModel):
    breed: LivestockBreed
    predicted_count: int
    total_predicted_weight: float
    order_required_count: int
    order_gap: int
    restock_planned_count: int
    restock_plans: List[int] = []
    market_orders: List[int] = []


class SlaughterSummaryOut(BaseModel):
    start_date: datetime
    end_date: datetime
    summary: List[SlaughterSummaryItem]
    predictions: List[SlaughterPredictionOut] = []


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


class RestockPlanApprove(BaseModel):
    approved_by: int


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


class TodoCreate(BaseModel):
    category: TodoCategory
    title: str
    description: Optional[str] = None
    priority: AlertUrgency = AlertUrgency.MEDIUM
    related_id: Optional[int] = None
    assignee_id: Optional[int] = None
    created_by_id: Optional[int] = None
    due_date: Optional[datetime] = None


class TodoUpdate(BaseModel):
    status: Optional[TodoStatus] = None
    assignee_id: Optional[int] = None
    description: Optional[str] = None
    priority: Optional[AlertUrgency] = None
    due_date: Optional[datetime] = None


class TodoClose(BaseModel):
    closed_by_id: int
    close_remark: Optional[str] = None


class TodoOut(BaseModel):
    id: int
    category: TodoCategory
    title: str
    description: Optional[str] = None
    status: TodoStatus
    priority: AlertUrgency
    related_id: Optional[int] = None
    assignee_id: Optional[int] = None
    created_by_id: Optional[int] = None
    completed_at: Optional[datetime] = None
    closed_by_id: Optional[int] = None
    closed_at: Optional[datetime] = None
    close_remark: Optional[str] = None
    created_at: datetime
    due_date: Optional[datetime] = None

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


class HealthAlertCreate(BaseModel):
    livestock_id: int
    health_record_id: Optional[int] = None
    assigned_vet_id: Optional[int] = None
    urgency: AlertUrgency = AlertUrgency.MEDIUM
    alert_type: Optional[str] = None
    description: Optional[str] = None
    symptoms: Optional[str] = None
    timeout_hours: int = 24


class AlertEscalateCheckResult(BaseModel):
    escalated_count: int
    details: List[HealthAlertOut]
