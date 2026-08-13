"""Health check utilities."""

from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Any


@dataclass
class HealthStatus:
    """Health status report."""

    service: str
    healthy: bool
    message: str
    timestamp: datetime
    details: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "service": self.service,
            "healthy": self.healthy,
            "message": self.message,
            "timestamp": self.timestamp.isoformat(),
            "details": self.details,
        }


class HealthChecker:
    """Health check coordinator."""

    def __init__(self):
        """Initialize health checker."""
        self._checks: Dict[str, callable] = {}

    def register_check(self, name: str, check_func: callable) -> None:
        """Register a health check function."""
        self._checks[name] = check_func

    def get_status(self) -> Dict[str, HealthStatus]:
        """Get status of all checks."""
        statuses = {}
        for name, check_func in self._checks.items():
            try:
                result = check_func()
                healthy = result.get("healthy", True)
                message = result.get("message", "OK")
                details = result.get("details", {})
            except Exception as e:
                healthy = False
                message = str(e)
                details = {"error": str(e)}
            
            statuses[name] = HealthStatus(
                service=name,
                healthy=healthy,
                message=message,
                timestamp=datetime.utcnow(),
                details=details,
            )
        return statuses

    def is_healthy(self) -> bool:
        """Check if all services are healthy."""
        statuses = self.get_status()
        return all(status.healthy for status in statuses.values())
