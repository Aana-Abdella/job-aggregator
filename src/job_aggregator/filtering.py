"""Query filtering utilities."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class FilterCondition:
    """Single filter condition."""

    field: str
    operator: str  # eq, ne, gt, lt, gte, lte, in, like, ilike
    value: Any

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "field": self.field,
            "operator": self.operator,
            "value": self.value,
        }


@dataclass
class FilterQuery:
    """Filter query builder."""

    conditions: List[FilterCondition] = field(default_factory=list)
    logical_operator: str = "and"  # and, or

    def add_condition(
        self,
        field: str,
        operator: str,
        value: Any,
    ) -> "FilterQuery":
        """Add a filter condition."""
        self.conditions.append(FilterCondition(field, operator, value))
        return self

    def equals(self, field: str, value: Any) -> "FilterQuery":
        """Add equality condition."""
        return self.add_condition(field, "eq", value)

    def not_equals(self, field: str, value: Any) -> "FilterQuery":
        """Add not-equal condition."""
        return self.add_condition(field, "ne", value)

    def greater_than(self, field: str, value: Any) -> "FilterQuery":
        """Add greater-than condition."""
        return self.add_condition(field, "gt", value)

    def less_than(self, field: str, value: Any) -> "FilterQuery":
        """Add less-than condition."""
        return self.add_condition(field, "lt", value)

    def in_list(self, field: str, values: List[Any]) -> "FilterQuery":
        """Add IN condition."""
        return self.add_condition(field, "in", values)

    def contains(self, field: str, value: str) -> "FilterQuery":
        """Add LIKE condition (case-sensitive)."""
        return self.add_condition(field, "like", value)

    def icontains(self, field: str, value: str) -> "FilterQuery":
        """Add ILIKE condition (case-insensitive)."""
        return self.add_condition(field, "ilike", value)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "conditions": [c.to_dict() for c in self.conditions],
            "logical_operator": self.logical_operator,
        }

    def clear(self) -> "FilterQuery":
        """Clear all conditions."""
        self.conditions.clear()
        return self


def build_filter(logical_operator: str = "and") -> FilterQuery:
    """Create a new filter query builder."""
    return FilterQuery(logical_operator=logical_operator)
