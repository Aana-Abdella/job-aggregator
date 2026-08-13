"""File handling utilities."""

import os
from pathlib import Path
from typing import Optional, List


class FileHandler:
    """Utilities for file operations."""

    @staticmethod
    def exists(path: str) -> bool:
        """Check if file or directory exists."""
        return os.path.exists(path)

    @staticmethod
    def is_file(path: str) -> bool:
        """Check if path is a file."""
        return os.path.isfile(path)

    @staticmethod
    def is_dir(path: str) -> bool:
        """Check if path is a directory."""
        return os.path.isdir(path)

    @staticmethod
    def create_dir(path: str, exist_ok: bool = True) -> None:
        """Create directory."""
        Path(path).mkdir(parents=True, exist_ok=exist_ok)

    @staticmethod
    def read_file(path: str) -> str:
        """Read file contents."""
        with open(path, "r", encoding="utf-8") as f:
            return f.read()

    @staticmethod
    def write_file(path: str, content: str, overwrite: bool = True) -> None:
        """Write file contents."""
        if not overwrite and FileHandler.exists(path):
            raise FileExistsError(f"File already exists: {path}")
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)

    @staticmethod
    def append_file(path: str, content: str) -> None:
        """Append to file."""
        with open(path, "a", encoding="utf-8") as f:
            f.write(content)

    @staticmethod
    def delete_file(path: str) -> None:
        """Delete file."""
        os.remove(path)

    @staticmethod
    def list_files(path: str, pattern: Optional[str] = None) -> List[str]:
        """List files in directory."""
        files = []
        for item in os.listdir(path):
            if os.path.isfile(os.path.join(path, item)):
                if pattern is None or pattern in item:
                    files.append(item)
        return files

    @staticmethod
    def get_file_size(path: str) -> int:
        """Get file size in bytes."""
        return os.path.getsize(path)
