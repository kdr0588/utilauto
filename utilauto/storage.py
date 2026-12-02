"""Where bills are saved: a folder synced by Google Drive for Desktop.

Layout:  <My Drive>/23 Alcester Court/Utilities/<YYYY-MM>/<YYYY-MM-DD> <Label>.pdf
  - <YYYY-MM> is the month the script ran, so each monthly folder holds that
    month's bills for the workflow to pick up.
  - <YYYY-MM-DD> is the bill date shown on the portal.
"""
from __future__ import annotations

import hashlib
import os
import tempfile
from datetime import date
from pathlib import Path
from typing import Optional


class DriveNotFoundError(RuntimeError):
    pass


def find_my_drive(configured: str = "", home: Optional[Path] = None) -> Path:
    """Return the local 'My Drive' folder that Google Drive for Desktop syncs."""
    if configured:
        p = Path(configured).expanduser()
        if not p.is_dir():
            raise DriveNotFoundError(f"Configured Drive folder does not exist: {p}")
        return p

    home = home or Path.home()
    cloud = home / "Library" / "CloudStorage"
    candidates = sorted(cloud.glob("GoogleDrive-*/My Drive")) if cloud.is_dir() else []
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        # Older Drive for Desktop versions mounted a volume, and Backup and Sync
        # used ~/Google Drive.
        for legacy in (Path("/Volumes/GoogleDrive/My Drive"), home / "Google Drive" / "My Drive", home / "Google Drive"):
            if legacy.is_dir():
                return legacy
        raise DriveNotFoundError(
            "Google Drive for Desktop folder not found. Install and sign in to Drive for Desktop, "
            "or set drive.my_drive_path in config.toml."
        )
    names = ", ".join(str(c) for c in candidates)
    raise DriveNotFoundError(
        f"More than one Google Drive account is signed in ({names}). "
        "Set drive.my_drive_path in config.toml to the one to use."
    )


def month_folder(base: Path, run_day: date) -> Path:
    return base / run_day.strftime("%Y-%m")


def bill_filename(bill_date: Optional[date], label: str, run_day: date) -> str:
    if bill_date:
        return f"{bill_date.isoformat()} {label}.pdf"
    return f"{run_day.isoformat()} {label} (bill date unknown).pdf"


def has_bill_this_month(base: Path, label: str, run_day: date) -> bool:
    folder = month_folder(base, run_day)
    return folder.is_dir() and any(folder.glob(f"* {label}*.pdf"))


def bill_already_saved(base: Path, label: str, bill_date: date) -> Optional[Path]:
    """Any month folder already holding this provider's bill for this bill date."""
    if not base.is_dir():
        return None
    for p in base.glob(f"*/{bill_date.isoformat()} {label}.pdf"):
        return p
    return None


def same_content_saved(base: Path, label: str, data: bytes) -> Optional[Path]:
    digest = hashlib.sha256(data).hexdigest()
    if not base.is_dir():
        return None
    for p in base.glob(f"*/* {label}*.pdf"):
        try:
            if hashlib.sha256(p.read_bytes()).hexdigest() == digest:
                return p
        except OSError:
            continue
    return None


def write_atomic(target: Path, data: bytes) -> Path:
    """Write to a temp file in the same folder, then rename, so Drive never syncs half a file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".utilauto-", suffix=".part", dir=str(target.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return target


def is_pdf(data: bytes) -> bool:
    return data[:1024].lstrip().startswith(b"%PDF")
