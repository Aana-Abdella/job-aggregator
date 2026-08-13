"""Datetime utilities."""

from datetime import datetime, timedelta, timezone
from typing import Optional


def now_utc() -> datetime:
    """Get current time in UTC."""
    return datetime.now(timezone.utc)


def to_utc(dt: datetime) -> datetime:
    """Convert datetime to UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_datetime(dt: datetime, fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    """Format datetime as string."""
    return dt.strftime(fmt)


def format_timestamp(dt: datetime) -> str:
    """Format datetime as ISO 8601 string."""
    return dt.isoformat()


def parse_datetime(date_string: str) -> datetime:
    """Parse ISO 8601 datetime string."""
    return datetime.fromisoformat(date_string.replace("Z", "+00:00"))


def get_relative_time(dt: datetime) -> str:
    """Get relative time description (e.g., '2 hours ago')."""
    now = now_utc()
    delta = now - to_utc(dt)
    
    seconds = int(delta.total_seconds())
    if seconds < 60:
        return f"{seconds} second{'s' if seconds != 1 else ''} ago"
    
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} minute{'s' if minutes != 1 else ''} ago"
    
    hours = minutes // 60
    if hours < 24:
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    
    days = hours // 24
    if days < 7:
        return f"{days} day{'s' if days != 1 else ''} ago"
    
    weeks = days // 7
    if weeks < 4:
        return f"{weeks} week{'s' if weeks != 1 else ''} ago"
    
    months = days // 30
    if months < 12:
        return f"{months} month{'s' if months != 1 else ''} ago"
    
    years = days // 365
    return f"{years} year{'s' if years != 1 else ''} ago"


def is_past(dt: datetime) -> bool:
    """Check if datetime is in the past."""
    return to_utc(dt) < now_utc()


def is_future(dt: datetime) -> bool:
    """Check if datetime is in the future."""
    return to_utc(dt) > now_utc()


def is_within_hours(dt: datetime, hours: int) -> bool:
    """Check if datetime is within specified hours."""
    delta = now_utc() - to_utc(dt)
    return delta < timedelta(hours=hours)


def add_days(dt: datetime, days: int) -> datetime:
    """Add days to datetime."""
    return dt + timedelta(days=days)


def add_hours(dt: datetime, hours: int) -> datetime:
    """Add hours to datetime."""
    return dt + timedelta(hours=hours)
