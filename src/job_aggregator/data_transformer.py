"""Data transformation utilities."""

from typing import Any, Callable, Dict, List, Optional


class DataTransformer:
    """Transform data between formats."""

    @staticmethod
    def to_dict(obj: Any) -> Dict:
        """Convert object to dictionary."""
        if hasattr(obj, "__dict__"):
            return obj.__dict__
        if hasattr(obj, "to_dict"):
            return obj.to_dict()
        return {"value": obj}

    @staticmethod
    def flatten_dict(data: Dict, parent_key: str = "", sep: str = "_") -> Dict:
        """Flatten nested dictionary."""
        items: List = []
        for key, value in data.items():
            new_key = f"{parent_key}{sep}{key}" if parent_key else key
            if isinstance(value, dict):
                items.extend(
                    DataTransformer.flatten_dict(value, new_key, sep=sep).items()
                )
            else:
                items.append((new_key, value))
        return dict(items)

    @staticmethod
    def nest_dict(data: Dict, sep: str = "_") -> Dict:
        """Convert flat dictionary to nested."""
        result = {}
        for key, value in data.items():
            parts = key.split(sep)
            current = result
            for part in parts[:-1]:
                if part not in current:
                    current[part] = {}
                current = current[part]
            current[parts[-1]] = value
        return result

    @staticmethod
    def map_keys(data: Dict, key_mapping: Dict[str, str]) -> Dict:
        """Map dictionary keys to new names."""
        return {key_mapping.get(k, k): v for k, v in data.items()}

    @staticmethod
    def filter_keys(data: Dict, keys: List[str], keep: bool = True) -> Dict:
        """Filter dictionary keys."""
        if keep:
            return {k: v for k, v in data.items() if k in keys}
        return {k: v for k, v in data.items() if k not in keys}

    @staticmethod
    def transform_values(
        data: Dict, transformers: Dict[str, Callable]
    ) -> Dict:
        """Apply transformers to specific keys."""
        result = data.copy()
        for key, transformer in transformers.items():
            if key in result:
                result[key] = transformer(result[key])
        return result
