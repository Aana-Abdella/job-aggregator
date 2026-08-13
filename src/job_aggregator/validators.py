"""Data validation utilities."""

import re
from typing import Any, Optional
from urllib.parse import urlparse

from job_aggregator.exceptions import ValidationException


def validate_email(email: str) -> str:
    """
    Validate email format.
    
    Args:
        email: Email address to validate
        
    Returns:
        Validated email (lowercased)
        
    Raises:
        ValidationException: If email is invalid
    """
    email = email.strip().lower()
    pattern = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
    
    if not re.match(pattern, email):
        raise ValidationException(f"Invalid email format: {email}")
    
    return email


def validate_url(url: str) -> str:
    """
    Validate URL format.
    
    Args:
        url: URL to validate
        
    Returns:
        Validated URL
        
    Raises:
        ValidationException: If URL is invalid
    """
    try:
        result = urlparse(url)
        if not all([result.scheme, result.netloc]):
            raise ValidationException(f"Invalid URL: {url}")
        return url
    except Exception as e:
        raise ValidationException(f"URL validation error: {e}")


def validate_positive_int(value: Any, field_name: str = "value") -> int:
    """
    Validate that value is a positive integer.
    
    Args:
        value: Value to validate
        field_name: Name of the field for error messages
        
    Returns:
        Validated integer
        
    Raises:
        ValidationException: If value is not a positive integer
    """
    try:
        int_value = int(value)
        if int_value <= 0:
            raise ValidationException(f"{field_name} must be positive, got {int_value}")
        return int_value
    except (ValueError, TypeError) as e:
        raise ValidationException(f"{field_name} must be an integer: {e}")


def validate_non_empty_string(value: Any, field_name: str = "value") -> str:
    """
    Validate that value is a non-empty string.
    
    Args:
        value: Value to validate
        field_name: Name of the field for error messages
        
    Returns:
        Validated string
        
    Raises:
        ValidationException: If value is empty or not a string
    """
    if not isinstance(value, str) or not value.strip():
        raise ValidationException(f"{field_name} must be a non-empty string")
    return value.strip()


def validate_choice(value: Any, choices: list[str], field_name: str = "value") -> str:
    """
    Validate that value is one of the allowed choices.
    
    Args:
        value: Value to validate
        choices: List of allowed choices
        field_name: Name of the field for error messages
        
    Returns:
        Validated choice
        
    Raises:
        ValidationException: If value is not in choices
    """
    if value not in choices:
        raise ValidationException(
            f"{field_name} must be one of {choices}, got {value}"
        )
    return value
