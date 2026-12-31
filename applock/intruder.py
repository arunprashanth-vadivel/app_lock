"""React to a failed PIN: photograph whoever is there, and email it.

All of it runs on a background thread. A camera that takes four seconds to
warm up, or a mail server that never answers, must not freeze the lock screen
or hold up the app it is guarding.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Callable, Optional, Tuple

from . import camera, mailer
from .config import Config

PHOTO_DIR_NAME = "intruders"
KEEP_PHOTOS = 40          # oldest are pruned beyond this


def photo_dir(config: Config) -> Path:
    return config.path.parent / PHOTO_DIR_NAME


def _prune(folder: Path, keep: int = KEEP_PHOTOS) -> None:
    try:
        shots = sorted(folder.glob("*.jpg"), key=lambda p: p.stat().st_mtime)
        for old in shots[:-keep]:
            old.unlink(missing_ok=True)
    except OSError:
        pass


def capture_now(config: Config, tag: str = "test") -> Tuple[Optional[Path], str]:
    """Take one photo and return where it landed."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in tag)[:40]
    target = photo_dir(config) / f"{stamp}_{safe}.jpg"

    ok, detail = camera.capture(target, device=int(config.get("alert_camera", 0)))
    if not ok:
        return None, detail
    if camera.looks_blank(target):
        detail += " (the frame is black -- lens cover, or the camera is in use)"
    _prune(photo_dir(config))
    return target, detail


def alerts_ready(config: Config) -> Tuple[bool, str]:
    """Is there enough configuration to actually send something?"""
    if not config.get("alerts_enabled", False):
        return False, "Alerts are switched off."
    if not (config.get("alert_email_from") or "").strip():
        return False, "No Gmail address has been set."
    if not config.mail_password():
        return False, "No app password has been saved."
    return True, "Ready."


def report_failure(config: Config, app_name: str, attempts: int,
                   on_done: Optional[Callable[[bool, str], None]] = None) -> None:
    """Fire and forget: photograph and email a failed attempt."""
    ready, why = alerts_ready(config)
    if not ready:
        if on_done:
            on_done(False, why)
        return

    def work() -> None:
        when = time.strftime("%Y-%m-%d %H:%M:%S")
        shot, detail = capture_now(config, app_name)
        if shot is None:
            config.log(f"ALERT could not photograph the failed attempt: {detail}")

        ok, message = mailer.send_alert(
            address=config.get("alert_email_from", ""),
            app_password=config.mail_password(),
            to=config.get("alert_email_to", "") or config.get("alert_email_from", ""),
            app_name=app_name,
            when=when,
            attempts=attempts,
            photo=shot,
        )
        config.log(f"ALERT wrong PIN on {app_name} - "
                   f"{'emailed' if ok else 'email failed: ' + message}")

        if shot is not None and not config.get("alert_keep_local", True):
            try:
                shot.unlink(missing_ok=True)
            except OSError:
                pass
        if on_done:
            on_done(ok, message)

    threading.Thread(target=work, name="AppLockAlert", daemon=True).start()


def send_test(config: Config, with_photo: bool,
              on_done: Callable[[bool, str], None]) -> None:
    """Used by the Settings screen so the user can prove it works."""

    def work() -> None:
        shot = None
        note = ""
        if with_photo:
            shot, detail = capture_now(config, "test")
            if shot is None:
                note = f" Camera: {detail}"
        ok, message = mailer.send_test(
            address=config.get("alert_email_from", ""),
            app_password=config.mail_password(),
            to=config.get("alert_email_to", "") or config.get("alert_email_from", ""),
            attachment=shot,
        )
        if shot is not None and not config.get("alert_keep_local", True):
            try:
                shot.unlink(missing_ok=True)
            except OSError:
                pass
        on_done(ok, message + note)

    threading.Thread(target=work, name="AppLockAlertTest", daemon=True).start()
