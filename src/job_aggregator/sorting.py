"""Query sorting utilities."""

from dataclasses import dataclass, field
from typing import List, Dict, Any


@dataclass
class SortField:
    """Single sort field specification."""

    field: str
    ascending: bool = True

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "field": self.field,
            "ascending": self.ascending,
        }

    @property
    def direction(self) -> str:
        """Get direction string (ASC/DESC)."""
        return "ASC" if self.ascending else "DESC"


@dataclass
class SortQuery:
    """Sort query builder."""

    fields: List[SortField] = field(default_factory=list)

    def add_sort(self, field: str, ascending: bool = True) -> "SortQuery":
        """Add a sort field."""
        self.fields.append(SortField(field, ascending))
        return self

    def asc(self, field: str) -> "SortQuery":
        """Add ascending sort."""
        return self.add_sort(field, ascending=True)

    def desc(self, field: str) -> "SortQuery":
        """Add descending sort."""
        return self.add_sort(field, ascending=False)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "fields": [f.to_dict() for f in self.fields],
        }

    def to_sql_order_by(self) -> str:
        """Generate SQL ORDER BY clause."""
        if not self.fields:
            return ""
        order_parts = [f"{f.field} {f.direction}" for f in self.fields]
        return "ORDER BY " + ", ".join(order_parts)

    def clear(self) -> "SortQuery":
        """Clear all sort fields."""
        self.fields.clear()
        return self


def build_sort() -> SortQuery:
    """Create a new sort query builder."""
    return SortQuery()
