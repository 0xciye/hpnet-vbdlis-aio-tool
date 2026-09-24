from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path

from fastapi import UploadFile


logger = logging.getLogger(__name__)


def storage_root() -> Path:
    configured = os.environ.get("RELEASE_STORAGE_DIR", "")
    return Path(configured) if configured else Path(__file__).resolve().parents[1] / ".data" / "releases"


def stored_path(release_id: str, kind: str) -> Path:
    if kind not in {"installer", "update"}:
        raise ValueError("Loại tệp phát hành không hợp lệ.")
    return storage_root() / release_id / ("installer.exe" if kind == "installer" else "update.zip")


def save_upload(upload: UploadFile, release_id: str, kind: str) -> tuple[str, int, str]:
    filename = Path(upload.filename or "").name
    expected_suffix = ".exe" if kind == "installer" else ".zip"
    if not filename.casefold().endswith(expected_suffix):
        raise ValueError(f"Tệp {kind} phải có đuôi {expected_suffix}.")
    destination = stored_path(release_id, kind)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    digest = hashlib.sha256()
    size = 0
    limit = int(os.environ.get("MAX_RELEASE_FILE_BYTES", str(4_000_000_000)))
    try:
        with temporary.open("wb") as target:
            while chunk := upload.file.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise ValueError("Tệp phát hành vượt quá giới hạn dung lượng.")
                digest.update(chunk)
                target.write(chunk)
        if size < 2:
            raise ValueError("Tệp phát hành trống hoặc không hợp lệ.")
        with temporary.open("rb") as source:
            signature = source.read(2)
        expected_signature = b"MZ" if kind == "installer" else b"PK"
        if signature != expected_signature:
            raise ValueError("Nội dung tệp không đúng định dạng đã chọn.")
        temporary.replace(destination)
        return filename, size, digest.hexdigest()
    finally:
        if temporary.exists():
            temporary.unlink()


def delete_release_files(release_id: str) -> None:
    for kind in ("installer", "update"):
        path = stored_path(release_id, kind)
        if path.exists():
            path.unlink()
    directory = storage_root() / release_id
    if directory.exists() and not any(directory.iterdir()):
        directory.rmdir()


def cleanup_superseded_release_files(session, product_id: str, channel: str, keep_release_id: str) -> list[str]:
    """Remove physical binaries for older releases in the same update channel.

    Release rows remain in the database for audit/history and rollback metadata;
    only their stored ``installer.exe`` and ``update.zip`` files are removed.
    Cleanup is best-effort so a successful, already-committed publication is
    never reported as failed because an old artifact is locked on disk.
    """

    from sqlalchemy import select

    from .models import UpdateRelease

    release_ids = session.scalars(
        select(UpdateRelease.id).where(
            UpdateRelease.product_id == product_id,
            UpdateRelease.channel == channel,
            UpdateRelease.id != keep_release_id,
        )
    ).all()
    removed: list[str] = []
    for release_id in release_ids:
        try:
            delete_release_files(release_id)
            removed.append(release_id)
        except OSError:
            logger.warning("Unable to remove superseded release files for %s", release_id, exc_info=True)
    return removed
