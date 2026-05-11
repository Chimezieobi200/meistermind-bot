"""
Shared utilities for WAT framework tools.
Import with: from tools.utils import load_env
"""

import os
from pathlib import Path
from dotenv import load_dotenv


def load_env() -> None:
    """Load .env from the project root."""
    root = Path(__file__).parent.parent
    load_dotenv(root / ".env")


def get_env(key: str) -> str:
    """Return an env variable or raise a clear error if missing."""
    value = os.getenv(key)
    if not value:
        raise EnvironmentError(
            f"Missing required environment variable: {key}\n"
            f"Add it to your .env file."
        )
    return value


def tmp_path(filename: str) -> Path:
    """Return an absolute path inside .tmp/, creating the dir if needed."""
    path = Path(__file__).parent.parent / ".tmp" / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    return path
