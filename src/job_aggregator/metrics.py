"""Metrics collection utilities."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, Any, List


@dataclass
class Metric:
    """Single metric."""

    name: str
    value: float
    timestamp: datetime
    tags: Dict[str, str] = field(default_factory=dict)


class MetricsCollector:
    """Collect and aggregate metrics."""

    def __init__(self):
        """Initialize metrics collector."""
        self._metrics: List[Metric] = []

    def record(self, name: str, value: float, tags: Dict[str, str] = None) -> None:
        """Record a metric."""
        metric = Metric(name, value, datetime.utcnow(), tags or {})
        self._metrics.append(metric)

    def get_metrics(self, name: str = None) -> List[Metric]:
        """Get all or filtered metrics."""
        if name:
            return [m for m in self._metrics if m.name == name]
        return self._metrics

    def get_latest(self, name: str) -> Metric:
        """Get latest metric by name."""
        matching = [m for m in self._metrics if m.name == name]
        return matching[-1] if matching else None

    def get_summary(self, name: str) -> Dict[str, Any]:
        """Get summary statistics for a metric."""
        matching = [m for m in self._metrics if m.name == name]
        if not matching:
            return {}
        
        values = [m.value for m in matching]
        return {
            "name": name,
            "count": len(values),
            "sum": sum(values),
            "min": min(values),
            "max": max(values),
            "avg": sum(values) / len(values),
            "latest": values[-1],
        }

    def clear(self) -> None:
        """Clear all metrics."""
        self._metrics.clear()
