from enum import Enum


class LivestockBreed(str, Enum):
    CATTLE = "cattle"
    SHEEP = "sheep"
    PIG = "pig"
    CHICKEN = "chicken"


class LivestockStatus(str, Enum):
    ACTIVE = "active"
    QUARANTINE = "quarantine"
    SLAUGHTERED = "slaughtered"
    DEAD = "dead"


class FeedType(str, Enum):
    ROUGHAGE = "roughage"
    CONCENTRATE = "concentrate"
    MINERAL = "mineral"
    PREMIX = "premix"


class HealthCheckResult(str, Enum):
    NORMAL = "normal"
    ABNORMAL = "abnormal"
    CRITICAL = "critical"


class AlertUrgency(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AlertStatus(str, Enum):
    PENDING = "pending"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    TRANSFERRED = "transferred"
    ESCALATED = "escalated"
    RESOLVED = "resolved"


class AlertTimelineAction(str, Enum):
    CREATED = "created"
    ASSIGNED = "assigned"
    ACCEPTED = "accepted"
    IN_PROGRESS = "in_progress"
    TRANSFERRED = "transferred"
    ESCALATED = "escalated"
    RESOLVED = "resolved"
    COMMENT = "comment"


class VaccineRequestStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    PROCUREMENT_NOTIFIED = "procurement_notified"
    LOCKED = "locked"


class SlaughterPredictionStatus(str, Enum):
    PREDICTED = "predicted"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


class RestockPlanStatus(str, Enum):
    DRAFT = "draft"
    APPROVED = "approved"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


class UserRole(str, Enum):
    BREEDER = "breeder"
    VET = "vet"
    FARM_MANAGER = "farm_manager"
    PROCUREMENT = "procurement"


class NotificationType(str, Enum):
    HEALTH_ALERT = "health_alert"
    FEEDING_PLAN_CHANGE = "feeding_plan_change"
    SLAUGHTER_PREDICTION = "slaughter_prediction"
    VACCINE_LOW_STOCK = "vaccine_low_stock"
    ALERT_ESCALATION = "alert_escalation"
    RESTOCK_PLAN = "restock_plan"
    FEED_LOW_STOCK = "feed_low_stock"
    RESTOCK_TASK = "restock_task"


class FeedingInstructionStatus(str, Enum):
    PENDING = "pending"
    EXECUTED = "executed"
    CANCELLED = "cancelled"


class FeedingPlanStatus(str, Enum):
    ACTIVE = "active"
    MODIFIED = "modified"
    DISABLED = "disabled"


class FeedingPlanChangeType(str, Enum):
    CREATED = "created"
    MODIFIED = "modified"
    DISABLED = "disabled"


class InventoryOperationType(str, Enum):
    RESTOCK = "restock"
    CONSUME = "consume"
    LOCK = "lock"
    UNLOCK = "unlock"
    ADJUST = "adjust"


class TodoStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CLOSED = "closed"


class TodoCategory(str, Enum):
    FEED_RESTOCK = "feed_restock"
    VACCINE_RESTOCK = "vaccine_restock"
    LIVESTOCK_RESTOCK = "livestock_restock"
