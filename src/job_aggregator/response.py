"""Response and result utilities."""

from dataclasses import dataclass
from typing import Any, Dict, Generic, Optional, TypeVar

T = TypeVar("T")


@dataclass
class ApiResponse(Generic[T]):
    """Standard API response wrapper."""

    success: bool
    data: Optional[T] = None
    error: Optional[str] = None
    message: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "success": self.success,
            "data": self.data,
            "error": self.error,
            "message": self.message,
        }


def success_response(data: Any, message: Optional[str] = None) -> ApiResponse:
    """Create a success response."""
    return ApiResponse(success=True, data=data, message=message)


def error_response(error: str, message: Optional[str] = None) -> ApiResponse:
    """Create an error response."""
    return ApiResponse(success=False, error=error, message=message)


@dataclass
class Result(Generic[T]):
    """Result type for operations that can fail."""

    ok: bool
    value: Optional[T] = None
    error: Optional[str] = None

    @classmethod
    def from_value(cls, value: T) -> "Result[T]":
        """Create success result."""
        return cls(ok=True, value=value)

    @classmethod
    def from_error(cls, error: str) -> "Result[T]":
        """Create error result."""
        return cls(ok=False, error=error)

    def is_ok(self) -> bool:
        """Check if result is successful."""
        return self.ok

    def is_err(self) -> bool:
        """Check if result is an error."""
        return not self.ok

    def unwrap(self) -> T:
        """Unwrap the value or raise exception."""
        if self.ok and self.value is not None:
            return self.value
        raise Exception(f"Result error: {self.error}")

    def unwrap_or(self, default: T) -> T:
        """Unwrap the value or return default."""
        if self.ok and self.value is not None:
            return self.value
        return default
