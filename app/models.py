from datetime import datetime
from sqlalchemy import (
    Column, Integer, String, Float, DateTime, ForeignKey, Text, Boolean, Enum as SAEnum
)
from sqlalchemy.orm import relationship
from app.database import Base
from app.utils.enums import (
    LivestockBreed, LivestockStatus, FeedType, HealthCheckResult,
    AlertUrgency, AlertStatus, VaccineRequestStatus,
    SlaughterPredictionStatus, RestockPlanStatus, UserRole,
    NotificationType, FeedingInstructionStatus,
    FeedingPlanStatus, FeedingPlanChangeType, AlertTimelineAction,
    InventoryOperationType, TodoStatus, TodoCategory,
)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    role = Column(SAEnum(UserRole), nullable=False)
    phone = Column(String(20))
    specialties = Column(String(255))

    notifications = relationship("Notification", back_populates="user")
    alert_assignments = relationship("HealthAlert", foreign_keys="HealthAlert.assigned_vet_id", back_populates="assigned_vet")
    escalated_alerts = relationship("HealthAlert", foreign_keys="HealthAlert.escalated_to_id", back_populates="escalated_to")
    assigned_todos = relationship("Todo", foreign_keys="Todo.assignee_id", back_populates="assignee")
    todo_creators = relationship("Todo", foreign_keys="Todo.created_by_id", back_populates="created_by")


class Livestock(Base):
    __tablename__ = "livestock"

    id = Column(Integer, primary_key=True, index=True)
    ear_tag = Column(String(50), unique=True, nullable=False, index=True)
    breed = Column(SAEnum(LivestockBreed), nullable=False)
    birth_date = Column(DateTime, nullable=False)
    weight = Column(Float, nullable=False, default=0.0)
    status = Column(SAEnum(LivestockStatus), default=LivestockStatus.ACTIVE)
    pen_number = Column(String(50))
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    health_records = relationship("HealthRecord", back_populates="livestock")
    feeding_instructions = relationship("FeedingInstruction", back_populates="livestock")
    vaccination_records = relationship("VaccinationRecord", back_populates="livestock")
    growth_records = relationship("GrowthRecord", back_populates="livestock")
    slaughter_predictions = relationship("SlaughterPrediction", back_populates="livestock")

    @property
    def age_days(self):
        return (datetime.utcnow() - self.birth_date).days


class FeedInventory(Base):
    __tablename__ = "feed_inventory"

    id = Column(Integer, primary_key=True, index=True)
    feed_type = Column(SAEnum(FeedType), nullable=False)
    name = Column(String(100), nullable=False)
    stock_kg = Column(Float, nullable=False, default=0.0)
    safety_stock_kg = Column(Float, nullable=False, default=100.0)
    unit_price = Column(Float, default=0.0)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    feeding_instructions = relationship("FeedingInstruction", back_populates="feed")
    inventory_logs = relationship("FeedInventoryLog", back_populates="feed")


class VaccineInventory(Base):
    __tablename__ = "vaccine_inventory"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    applicable_breed = Column(SAEnum(LivestockBreed), nullable=False)
    stock_doses = Column(Integer, nullable=False, default=0)
    safety_stock_doses = Column(Integer, nullable=False, default=50)
    is_locked = Column(Boolean, default=False)
    unit_price = Column(Float, default=0.0)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    vaccination_records = relationship("VaccinationRecord", back_populates="vaccine")
    restock_requests = relationship("VaccineRestockRequest", back_populates="vaccine")
    inventory_logs = relationship("VaccineInventoryLog", back_populates="vaccine")


class FeedInventoryLog(Base):
    __tablename__ = "feed_inventory_logs"

    id = Column(Integer, primary_key=True, index=True)
    feed_id = Column(Integer, ForeignKey("feed_inventory.id"), nullable=False)
    operation_type = Column(SAEnum(InventoryOperationType), nullable=False)
    quantity_kg = Column(Float, nullable=False)
    before_stock_kg = Column(Float, nullable=False)
    after_stock_kg = Column(Float, nullable=False)
    reference_type = Column(String(100))
    reference_id = Column(Integer)
    operator_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    remark = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

    feed = relationship("FeedInventory", back_populates="inventory_logs")
    operator = relationship("User", foreign_keys=[operator_id])


class VaccineInventoryLog(Base):
    __tablename__ = "vaccine_inventory_logs"

    id = Column(Integer, primary_key=True, index=True)
    vaccine_id = Column(Integer, ForeignKey("vaccine_inventory.id"), nullable=False)
    operation_type = Column(SAEnum(InventoryOperationType), nullable=False)
    quantity_doses = Column(Integer, nullable=False)
    before_stock_doses = Column(Integer, nullable=False)
    after_stock_doses = Column(Integer, nullable=False)
    locked = Column(Boolean, default=False)
    reference_type = Column(String(100))
    reference_id = Column(Integer)
    operator_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    remark = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

    vaccine = relationship("VaccineInventory", back_populates="inventory_logs")
    operator = relationship("User", foreign_keys=[operator_id])


class FeedingPlan(Base):
    __tablename__ = "feeding_plans"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=True)
    version = Column(Integer, nullable=False, default=1)
    status = Column(SAEnum(FeedingPlanStatus), default=FeedingPlanStatus.ACTIVE)
    breed = Column(SAEnum(LivestockBreed), nullable=False)
    age_days_min = Column(Integer, nullable=False)
    age_days_max = Column(Integer, nullable=False)
    weight_min = Column(Float, nullable=False)
    weight_max = Column(Float, nullable=False)
    daily_roughage_kg = Column(Float, nullable=False, default=0.0)
    daily_concentrate_kg = Column(Float, nullable=False, default=0.0)
    daily_mineral_kg = Column(Float, nullable=False, default=0.0)
    daily_premix_kg = Column(Float, nullable=False, default=0.0)
    notes = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    creator = relationship("User", foreign_keys=[created_by])
    changes = relationship("FeedingPlanChange", back_populates="plan")
    feeding_instructions = relationship("FeedingInstruction", back_populates="plan")


class FeedingPlanChange(Base):
    __tablename__ = "feeding_plan_changes"

    id = Column(Integer, primary_key=True, index=True)
    plan_id = Column(Integer, ForeignKey("feeding_plans.id"), nullable=False)
    change_type = Column(SAEnum(FeedingPlanChangeType), nullable=False)
    old_values = Column(Text)
    new_values = Column(Text)
    description = Column(Text)
    operator_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    plan = relationship("FeedingPlan", back_populates="changes")
    operator = relationship("User", foreign_keys=[operator_id])


class FeedingInstruction(Base):
    __tablename__ = "feeding_instructions"

    id = Column(Integer, primary_key=True, index=True)
    livestock_id = Column(Integer, ForeignKey("livestock.id"), nullable=False)
    feed_id = Column(Integer, ForeignKey("feed_inventory.id"), nullable=False)
    quantity_kg = Column(Float, nullable=False)
    scheduled_time = Column(DateTime, nullable=False)
    status = Column(SAEnum(FeedingInstructionStatus), default=FeedingInstructionStatus.PENDING)
    plan_id = Column(Integer, ForeignKey("feeding_plans.id"), nullable=True)
    plan_version = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    executed_at = Column(DateTime, nullable=True)
    executed_by = Column(Integer, ForeignKey("users.id"), nullable=True)

    livestock = relationship("Livestock", back_populates="feeding_instructions")
    feed = relationship("FeedInventory", back_populates="feeding_instructions")
    plan = relationship("FeedingPlan", back_populates="feeding_instructions")
    executor = relationship("User", foreign_keys=[executed_by])


class HealthRecord(Base):
    __tablename__ = "health_records"

    id = Column(Integer, primary_key=True, index=True)
    livestock_id = Column(Integer, ForeignKey("livestock.id"), nullable=False)
    vet_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    check_date = Column(DateTime, default=datetime.utcnow)
    temperature = Column(Float, nullable=True)
    heart_rate = Column(Integer, nullable=True)
    respiratory_rate = Column(Integer, nullable=True)
    weight_at_check = Column(Float, nullable=True)
    result = Column(SAEnum(HealthCheckResult), nullable=False)
    symptoms = Column(Text)
    diagnosis = Column(Text)
    treatment = Column(Text)
    notes = Column(Text)

    livestock = relationship("Livestock", back_populates="health_records")
    vet = relationship("User", foreign_keys=[vet_id])


class VaccinationRecord(Base):
    __tablename__ = "vaccination_records"

    id = Column(Integer, primary_key=True, index=True)
    livestock_id = Column(Integer, ForeignKey("livestock.id"), nullable=False)
    vaccine_id = Column(Integer, ForeignKey("vaccine_inventory.id"), nullable=False)
    vet_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    vaccination_date = Column(DateTime, default=datetime.utcnow)
    dose_number = Column(Integer, default=1)
    next_vaccination_date = Column(DateTime, nullable=True)
    batch_number = Column(String(100))

    livestock = relationship("Livestock", back_populates="vaccination_records")
    vaccine = relationship("VaccineInventory", back_populates="vaccination_records")
    vet = relationship("User", foreign_keys=[vet_id])


class HealthAlert(Base):
    __tablename__ = "health_alerts"

    id = Column(Integer, primary_key=True, index=True)
    health_record_id = Column(Integer, ForeignKey("health_records.id"), nullable=False)
    livestock_id = Column(Integer, ForeignKey("livestock.id"), nullable=False)
    urgency = Column(SAEnum(AlertUrgency), nullable=False)
    status = Column(SAEnum(AlertStatus), default=AlertStatus.PENDING)
    alert_type = Column(String(100), nullable=False)
    description = Column(Text)
    assigned_vet_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    escalated_to_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    escalated_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    resolved_at = Column(DateTime, nullable=True)
    timeout_hours = Column(Integer, default=24)

    health_record = relationship("HealthRecord")
    livestock = relationship("Livestock")
    assigned_vet = relationship("User", foreign_keys=[assigned_vet_id], back_populates="alert_assignments")
    escalated_to = relationship("User", foreign_keys=[escalated_to_id], back_populates="escalated_alerts")
    timeline = relationship("AlertTimeline", back_populates="alert", order_by="AlertTimeline.created_at.asc()")


class AlertTimeline(Base):
    __tablename__ = "alert_timelines"

    id = Column(Integer, primary_key=True, index=True)
    alert_id = Column(Integer, ForeignKey("health_alerts.id"), nullable=False)
    action = Column(SAEnum(AlertTimelineAction), nullable=False)
    operator_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    from_vet_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    to_vet_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    details = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

    alert = relationship("HealthAlert", back_populates="timeline")
    operator = relationship("User", foreign_keys=[operator_id])
    from_vet = relationship("User", foreign_keys=[from_vet_id])
    to_vet = relationship("User", foreign_keys=[to_vet_id])


class VaccineRestockRequest(Base):
    __tablename__ = "vaccine_restock_requests"

    id = Column(Integer, primary_key=True, index=True)
    vaccine_id = Column(Integer, ForeignKey("vaccine_inventory.id"), nullable=False)
    requested_doses = Column(Integer, nullable=False)
    status = Column(SAEnum(VaccineRequestStatus), default=VaccineRequestStatus.PENDING)
    requested_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    notes = Column(Text)

    vaccine = relationship("VaccineInventory", back_populates="restock_requests")
    requester = relationship("User", foreign_keys=[requested_by])
    approver = relationship("User", foreign_keys=[approved_by])


class GrowthRecord(Base):
    __tablename__ = "growth_records"

    id = Column(Integer, primary_key=True, index=True)
    livestock_id = Column(Integer, ForeignKey("livestock.id"), nullable=False)
    recorded_date = Column(DateTime, default=datetime.utcnow)
    weight = Column(Float, nullable=False)
    daily_gain = Column(Float, nullable=True)
    feed_conversion_ratio = Column(Float, nullable=True)
    notes = Column(Text)

    livestock = relationship("Livestock", back_populates="growth_records")


class SlaughterPrediction(Base):
    __tablename__ = "slaughter_predictions"

    id = Column(Integer, primary_key=True, index=True)
    livestock_id = Column(Integer, ForeignKey("livestock.id"), nullable=False)
    predicted_date = Column(DateTime, nullable=False)
    predicted_weight = Column(Float, nullable=False)
    confidence = Column(Float, default=0.0)
    status = Column(SAEnum(SlaughterPredictionStatus), default=SlaughterPredictionStatus.PREDICTED)
    calculation_date = Column(DateTime, nullable=False)
    calculated_at = Column(DateTime, default=datetime.utcnow)

    livestock = relationship("Livestock", back_populates="slaughter_predictions")


class MarketOrder(Base):
    __tablename__ = "market_orders"

    id = Column(Integer, primary_key=True, index=True)
    breed = Column(SAEnum(LivestockBreed), nullable=False)
    required_quantity = Column(Integer, nullable=False)
    required_by_date = Column(DateTime, nullable=False)
    fulfilled_quantity = Column(Integer, default=0)
    status = Column(String(50), default="pending")
    created_at = Column(DateTime, default=datetime.utcnow)


class RestockPlan(Base):
    __tablename__ = "restock_plans"

    id = Column(Integer, primary_key=True, index=True)
    breed = Column(SAEnum(LivestockBreed), nullable=False)
    quantity = Column(Integer, nullable=False)
    reason = Column(Text)
    status = Column(SAEnum(RestockPlanStatus), default=RestockPlanStatus.DRAFT)
    target_date = Column(DateTime, nullable=False)
    market_order_id = Column(Integer, ForeignKey("market_orders.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    approved_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_at = Column(DateTime, nullable=True)

    market_order = relationship("MarketOrder")
    approver = relationship("User", foreign_keys=[approved_by])


class Todo(Base):
    __tablename__ = "todos"

    id = Column(Integer, primary_key=True, index=True)
    category = Column(SAEnum(TodoCategory), nullable=False)
    title = Column(String(200), nullable=False)
    description = Column(Text)
    status = Column(SAEnum(TodoStatus), default=TodoStatus.PENDING)
    priority = Column(SAEnum(AlertUrgency), default=AlertUrgency.MEDIUM)
    related_id = Column(Integer, nullable=True)
    assignee_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    completed_at = Column(DateTime, nullable=True)
    closed_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    closed_at = Column(DateTime, nullable=True)
    close_remark = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    due_date = Column(DateTime, nullable=True)

    assignee = relationship("User", foreign_keys=[assignee_id], back_populates="assigned_todos")
    created_by = relationship("User", foreign_keys=[created_by_id], back_populates="todo_creators")
    closed_by = relationship("User", foreign_keys=[closed_by_id])


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    type = Column(SAEnum(NotificationType), nullable=False)
    title = Column(String(200), nullable=False)
    content = Column(Text, nullable=False)
    is_read = Column(Boolean, default=False)
    related_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="notifications")
