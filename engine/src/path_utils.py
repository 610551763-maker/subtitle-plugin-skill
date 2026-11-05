from __future__ import annotations

import sys
from pathlib import Path


def get_app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def get_bundle_dir() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass).resolve()
    return Path(__file__).resolve().parents[1]


def get_resource_path(relative_path: str | Path) -> Path:
    relative = Path(relative_path)
    if relative.is_absolute():
        return relative

    app_path = get_app_dir() / relative
    if app_path.exists():
        return app_path

    bundle_path = get_bundle_dir() / relative
    if bundle_path.exists():
        return bundle_path

    return app_path


def get_output_dir() -> Path:
    path = get_app_dir() / "output"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_debug_dir() -> Path:
    path = get_app_dir() / "debug"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_logs_dir() -> Path:
    path = get_app_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path
