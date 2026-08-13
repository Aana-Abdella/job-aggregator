"""Batch processing utilities."""

from typing import List, TypeVar, Callable, Any, Generator

T = TypeVar("T")
U = TypeVar("U")


def batch_iterator(items: List[T], batch_size: int) -> Generator[List[T], None, None]:
    """Iterate over items in batches."""
    for i in range(0, len(items), batch_size):
        yield items[i : i + batch_size]


def batch_process(
    items: List[T],
    processor: Callable[[T], U],
    batch_size: int = 10,
) -> List[U]:
    """Process items in batches."""
    results = []
    for batch in batch_iterator(items, batch_size):
        for item in batch:
            results.append(processor(item))
    return results


async def async_batch_process(
    items: List[T],
    processor: Callable,
    batch_size: int = 10,
) -> List[U]:
    """Async batch process items."""
    results = []
    for batch in batch_iterator(items, batch_size):
        batch_results = await processor(batch)
        results.extend(batch_results)
    return results


def chunked(items: List[T], size: int) -> List[List[T]]:
    """Split list into chunks."""
    return [items[i : i + size] for i in range(0, len(items), size)]
