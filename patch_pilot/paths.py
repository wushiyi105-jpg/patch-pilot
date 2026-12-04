"""Locations shipped inside the installed package and the user's private data root."""

from __future__ import annotations

import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
RESOURCES_DIR = PACKAGE_DIR / "resources"
TEMPLATES_DIR = RESOURCES_DIR / "templates"
STATIC_DIR = RESOURCES_DIR / "static"
MIGRATIONS_DIR = RESOURCES_DIR / "migrations"

DEFAULT_DATA_DIR = Path(os.environ.get("PATCH_PILOT_DATA_DIR", "./data")).expanduser()


def resolve_data_dir(value: str | Path | None = None) -> Path:
    path = Path(value) if value else DEFAULT_DATA_DIR
    if not path.is_absolute():
        path = Path.cwd() / path
    return path.resolve()


def workspace_root(data_dir: Path) -> Path:
    return data_dir / "cases"


def db_path(data_dir: Path) -> Path:
    return data_dir / "patch_pilot.sqlite3"


def secret_key_path(data_dir: Path) -> Path:
    return data_dir / "secret.key"
