"""Enumerations for job-related types."""

from enum import Enum


class JobStatus(str, Enum):
    """Job listing status."""

    ACTIVE = "active"
    CLOSED = "closed"
    UNKNOWN = "unknown"


class JobLevel(str, Enum):
    """Experience level required."""

    JUNIOR = "junior"
    MIDDLE = "middle"
    SENIOR = "senior"
    LEAD = "lead"
    UNKNOWN = "unknown"


class EmploymentType(str, Enum):
    """Type of employment."""

    FULL_TIME = "full_time"
    PART_TIME = "part_time"
    CONTRACT = "contract"
    TEMPORARY = "temporary"
    UNKNOWN = "unknown"


class WorkType(str, Enum):
    """Type of work location."""

    REMOTE = "remote"
    ONSITE = "onsite"
    HYBRID = "hybrid"
    UNKNOWN = "unknown"


class Currency(str, Enum):
    """Currency types."""

    USD = "USD"
    EUR = "EUR"
    GBP = "GBP"
    JPY = "JPY"
    CNY = "CNY"
    INR = "INR"
    UNKNOWN = "UNKNOWN"


class UserRole(str, Enum):
    """User roles in the system."""

    ADMIN = "admin"
    USER = "user"
    MODERATOR = "moderator"
    GUEST = "guest"


class AlertType(str, Enum):
    """Type of alert."""

    JOB_MATCH = "job_match"
    PRICE_ALERT = "price_alert"
    NOTIFICATION = "notification"
    WARNING = "warning"
    ERROR = "error"


class SortOrder(str, Enum):
    """Sort order for queries."""

    ASC = "asc"
    DESC = "desc"
