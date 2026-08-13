"""Simple dependency injection container."""

from typing import Any, Callable, Dict, Optional, Type, TypeVar

T = TypeVar("T")


class Container:
    """Simple IoC container."""

    def __init__(self):
        """Initialize container."""
        self._services: Dict[str, Any] = {}
        self._factories: Dict[str, Callable] = {}

    def register(self, name: str, instance: Any) -> None:
        """Register a service instance."""
        self._services[name] = instance

    def register_factory(self, name: str, factory: Callable) -> None:
        """Register a factory function."""
        self._factories[name] = factory

    def get(self, name: str) -> Any:
        """Get a service."""
        if name in self._services:
            return self._services[name]
        if name in self._factories:
            return self._factories[name]()
        raise ValueError(f"Service not found: {name}")

    def has(self, name: str) -> bool:
        """Check if service is registered."""
        return name in self._services or name in self._factories

    def register_singleton(self, name: str, factory: Callable) -> None:
        """Register singleton service."""
        instance = None

        def get_singleton():
            nonlocal instance
            if instance is None:
                instance = factory()
            return instance

        self.register_factory(name, get_singleton)


# Global container instance
_container = Container()


def get_container() -> Container:
    """Get global container."""
    return _container


def register(name: str, instance: Any) -> None:
    """Register service in global container."""
    _container.register(name, instance)


def get(name: str) -> Any:
    """Get service from global container."""
    return _container.get(name)
