"""Configuration helper utilities."""

from typing import Any, Dict, Optional, Type, TypeVar

T = TypeVar("T")


class ConfigParser:
    """Parse configuration from various sources."""

    @staticmethod
    def get_env(key: str, default: Optional[str] = None) -> Optional[str]:
        """Get configuration from environment variable."""
        import os

        return os.getenv(key, default)

    @staticmethod
    def get_env_int(key: str, default: int = 0) -> int:
        """Get integer from environment."""
        value = ConfigParser.get_env(key)
        return int(value) if value else default

    @staticmethod
    def get_env_bool(key: str, default: bool = False) -> bool:
        """Get boolean from environment."""
        value = ConfigParser.get_env(key, "").lower()
        if value in ("true", "1", "yes"):
            return True
        if value in ("false", "0", "no"):
            return False
        return default

    @staticmethod
    def get_env_list(key: str, separator: str = ",") -> list:
        """Get list from environment (comma-separated by default)."""
        value = ConfigParser.get_env(key, "")
        return [item.strip() for item in value.split(separator) if item.strip()]

    @staticmethod
    def merge_dicts(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
        """Deep merge two dictionaries."""
        result = base.copy()
        for key, value in override.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = ConfigParser.merge_dicts(result[key], value)
            else:
                result[key] = value
        return result
