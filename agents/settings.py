"""
settings.py - read settings from a `.env` file at the project root (if present) into os.environ.

Values already set in the environment win. Copy `.env.example` to `.env` and edit it; never commit `.env`.
"""
import os

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_env(path: str = os.path.join(PROJECT_ROOT, ".env")) -> int:
    """Load KEY=VALUE lines; returns how many keys were set."""
    if not os.path.exists(path):
        return 0
    count = 0
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key, value = key.strip(), value.strip().strip('"').strip("'")
            if key and value and key not in os.environ:
                os.environ[key] = value
                count += 1
    return count
