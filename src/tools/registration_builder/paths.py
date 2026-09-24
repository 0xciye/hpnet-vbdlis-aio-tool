"""Paths to assets bundled with the Excel → Đơn đăng ký tool."""

from __future__ import annotations

from pathlib import Path


def resource(relative: str | Path) -> Path:
    """Resolve a registration-builder asset in source and frozen layouts."""

    return Path(__file__).resolve().parent / relative


def default_template_path() -> Path:
    """Return the Word mẫu số 21 shipped with the application."""

    return resource("template/Mau_so_21.docx")
