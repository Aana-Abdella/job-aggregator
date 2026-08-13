"""Math and calculation utilities."""

from typing import List, Union
import math


def average(numbers: List[Union[int, float]]) -> float:
    """Calculate average of numbers."""
    return sum(numbers) / len(numbers) if numbers else 0


def median(numbers: List[Union[int, float]]) -> Union[int, float]:
    """Calculate median of numbers."""
    if not numbers:
        return 0
    sorted_nums = sorted(numbers)
    n = len(sorted_nums)
    if n % 2 == 1:
        return sorted_nums[n // 2]
    return (sorted_nums[n // 2 - 1] + sorted_nums[n // 2]) / 2


def variance(numbers: List[Union[int, float]]) -> float:
    """Calculate variance of numbers."""
    if not numbers:
        return 0
    avg = average(numbers)
    return sum((x - avg) ** 2 for x in numbers) / len(numbers)


def std_deviation(numbers: List[Union[int, float]]) -> float:
    """Calculate standard deviation."""
    return math.sqrt(variance(numbers))


def percentage(value: Union[int, float], total: Union[int, float]) -> float:
    """Calculate percentage."""
    return (value / total * 100) if total != 0 else 0


def clamp(value: Union[int, float], min_val: Union[int, float], 
          max_val: Union[int, float]) -> Union[int, float]:
    """Clamp value between min and max."""
    return max(min_val, min(value, max_val))


def round_to(value: float, decimal_places: int = 2) -> float:
    """Round to specific decimal places."""
    return round(value, decimal_places)
