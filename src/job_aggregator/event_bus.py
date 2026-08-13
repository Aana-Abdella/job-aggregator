"""Event system utilities."""

from dataclasses import dataclass
from typing import Callable, List, Dict, Any


@dataclass
class Event:
    """Base event class."""

    event_type: str
    data: Dict[str, Any]
    timestamp: float


class EventBus:
    """Simple event bus for pub/sub."""

    def __init__(self):
        """Initialize event bus."""
        self._subscribers: Dict[str, List[Callable]] = {}

    def subscribe(self, event_type: str, handler: Callable) -> None:
        """Subscribe to an event type."""
        if event_type not in self._subscribers:
            self._subscribers[event_type] = []
        self._subscribers[event_type].append(handler)

    def unsubscribe(self, event_type: str, handler: Callable) -> None:
        """Unsubscribe from an event type."""
        if event_type in self._subscribers:
            self._subscribers[event_type].remove(handler)

    def publish(self, event: Event) -> None:
        """Publish an event."""
        if event.event_type in self._subscribers:
            for handler in self._subscribers[event.event_type]:
                try:
                    handler(event)
                except Exception as e:
                    print(f"Error handling event: {e}")

    def clear(self) -> None:
        """Clear all subscribers."""
        self._subscribers.clear()
