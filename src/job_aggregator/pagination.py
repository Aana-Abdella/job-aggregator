"""Pagination utilities."""

from dataclasses import dataclass
from typing import Generic, List, TypeVar, Optional

T = TypeVar("T")


@dataclass
class PaginationParams:
    """Pagination parameters."""

    page: int = 1
    page_size: int = 20

    def __post_init__(self) -> None:
        """Validate parameters."""
        if self.page < 1:
            self.page = 1
        if self.page_size < 1:
            self.page_size = 20
        if self.page_size > 100:
            self.page_size = 100

    @property
    def offset(self) -> int:
        """Calculate offset for SQL queries."""
        return (self.page - 1) * self.page_size

    @property
    def limit(self) -> int:
        """Get limit for SQL queries."""
        return self.page_size


@dataclass
class PaginatedResponse(Generic[T]):
    """Paginated response container."""

    items: List[T]
    total: int
    page: int
    page_size: int

    @property
    def total_pages(self) -> int:
        """Calculate total number of pages."""
        return (self.total + self.page_size - 1) // self.page_size

    @property
    def has_next(self) -> bool:
        """Check if there's a next page."""
        return self.page < self.total_pages

    @property
    def has_previous(self) -> bool:
        """Check if there's a previous page."""
        return self.page > 1

    @property
    def start_index(self) -> int:
        """Get starting index of items on this page."""
        return (self.page - 1) * self.page_size + 1

    @property
    def end_index(self) -> int:
        """Get ending index of items on this page."""
        return min(self.page * self.page_size, self.total)


def create_paginated_response(
    items: List[T],
    total: int,
    page: int,
    page_size: int,
) -> PaginatedResponse[T]:
    """Create paginated response."""
    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )
