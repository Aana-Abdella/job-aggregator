"""Alert creation utilities."""

from dataclasses import dataclass, field
from typing import Optional, Dict, Any, List
from datetime import datetime
from job_aggregator.enums import AlertType


@dataclass
class Alert:
    """Alert data structure."""

    alert_type: AlertType
    title: str
    message: str
    timestamp: datetime = field(default_factory=datetime.utcnow)
    user_id: Optional[int] = None
    data: Dict[str, Any] = field(default_factory=dict)
    read: bool = False


class AlertBuilder:
    """Build alert objects."""

    def __init__(self):
        """Initialize alert builder."""
        self.alert_type: Optional[AlertType] = None
        self.title: Optional[str] = None
        self.message: Optional[str] = None
        self.user_id: Optional[int] = None
        self.data: Dict[str, Any] = {}

    def with_type(self, alert_type: AlertType) -> "AlertBuilder":
        """Set alert type."""
        self.alert_type = alert_type
        return self

    def with_title(self, title: str) -> "AlertBuilder":
        """Set alert title."""
        self.title = title
        return self

    def with_message(self, message: str) -> "AlertBuilder":
        """Set alert message."""
        self.message = message
        return self

    def with_user(self, user_id: int) -> "AlertBuilder":
        """Set user ID."""
        self.user_id = user_id
        return self

    def add_data(self, key: str, value: Any) -> "AlertBuilder":
        """Add data field."""
        self.data[key] = value
        return self

    def job_match(self, job_title: str, company: str, url: str) -> "AlertBuilder":
        """Create job match alert."""
        self.alert_type = AlertType.JOB_MATCH
        self.title = f"New job: {job_title} at {company}"
        self.message = f"Found a matching job opportunity for you"
        self.data = {"job_title": job_title, "company": company, "url": url}
        return self

    def build(self) -> Alert:
        """Build alert."""
        if not self.alert_type or not self.title or not self.message:
            raise ValueError("Alert must have type, title, and message")
        
        return Alert(
            alert_type=self.alert_type,
            title=self.title,
            message=self.message,
            user_id=self.user_id,
            data=self.data,
        )
