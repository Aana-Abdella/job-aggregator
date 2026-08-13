"""Context manager utilities."""

from contextlib import contextmanager
from typing import Any, Generator, Optional


@contextmanager
def timed_context(name: str = "Operation") -> Generator:
    """Context manager to measure execution time."""
    import time
    import logging

    logger = logging.getLogger(__name__)
    start_time = time.time()
    try:
        yield
    finally:
        elapsed = time.time() - start_time
        logger.info(f"{name} took {elapsed:.3f}s")


@contextmanager
def error_handling(default: Any = None) -> Generator:
    """Context manager for error handling."""
    try:
        yield
    except Exception as e:
        import logging

        logger = logging.getLogger(__name__)
        logger.exception(f"Error: {e}")
        if default is not None:
            return default


@contextmanager
def transaction_context() -> Generator:
    """Context manager for database transaction."""
    # Placeholder for transaction handling
    try:
        yield
    except Exception:
        # Rollback on error
        raise
    finally:
        # Commit on success
        pass


@contextmanager
def suppress_warnings() -> Generator:
    """Context manager to suppress warnings."""
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield
