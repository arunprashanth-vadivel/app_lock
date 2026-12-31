"""Configuration store for AppLock.

Everything lives in %APPDATA%\\AppLock\\config.json. The PIN is never stored --
only a PBKDF2-HMAC-SHA256 digest of it, alongside a per-install random salt.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

APP_NAME = "AppLock"

CONFIG_DIR = Path(os.environ.get("APPDATA") or Path.home()) / APP_NAME
CONFIG_FILE = CONFIG_DIR / "config.json"
LOG_FILE = CONFIG_DIR / "activity.log"

PBKDF2_ROUNDS = 240_000
SALT_BYTES = 16

# Locking any of these would make the machine unusable or would disable AppLock
# itself, so they can never be added to the protected list.
BLOCKED_EXES = {
    "csrss.exe", "winlogon.exe", "wininit.exe", "services.exe", "lsass.exe",
    "smss.exe", "svchost.exe", "system", "registry", "dwm.exe", "explorer.exe",
    "fontdrvhost.exe", "ctfmon.exe", "sihost.exe", "runtimebroker.exe",
    "python.exe", "pythonw.exe", "conhost.exe", "applock.exe",
}

DEFAULT_SETTINGS: Dict[str, Any] = {
    # Seconds an app stays unlocked after a successful PIN entry.
    "grace_period": 300,
    # Re-lock immediately once every instance of the app has closed, even if
    # the grace period has not expired yet.
    "relock_on_close": True,
    # Challenge apps that were already running when AppLock started.
    "lock_already_running": True,
    # Also challenge a locked app when the user switches to it, not just when
    # it launches. Without this, minimising an unlocked app is a way back in.
    "lock_on_focus": True,
    # Wrong PIN attempts allowed before a cooldown kicks in.
    "max_attempts": 3,
    # Cooldown length in seconds after max_attempts failures.
    "lockout_seconds": 30,
    # How often the watcher scans for new processes, in seconds.
    "scan_interval": 0.25,
    # Write unlock/denial events to activity.log.
    "log_activity": True,
    # Start with Windows.
    "autostart": False,

    # --- intruder alerts ----------------------------------------------------
    # Photograph whoever gets the PIN wrong and email the picture.
    "alerts_enabled": False,
    # Trigger on this many wrong attempts within one prompt.
    "alert_after_attempts": 1,
    # The Gmail account the alert is sent FROM. Its app password is kept
    # separately, encrypted -- see mail_password().
    "alert_email_from": "",
    # Where alerts go. Blank means send them to the account above.
    "alert_email_to": "",
    # Which camera, when there is more than one.
    "alert_camera": 0,
    # Keep a copy of each photo in %APPDATA%\AppLock\intruders.
    "alert_keep_local": True,
}


def _now() -> float:
    return time.time()


def hash_secret(secret: str, salt: Optional[bytes] = None) -> Dict[str, str]:
    """Derive a storable digest for a PIN or recovery key."""
    if salt is None:
        salt = secrets.token_bytes(SALT_BYTES)
    digest = hashlib.pbkdf2_hmac("sha256", secret.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return {
        "salt": base64.b64encode(salt).decode("ascii"),
        "hash": base64.b64encode(digest).decode("ascii"),
        "rounds": str(PBKDF2_ROUNDS),
    }


def verify_secret(secret: str, stored: Optional[Dict[str, str]]) -> bool:
    if not stored:
        return False
    try:
        salt = base64.b64decode(stored["salt"])
        expected = base64.b64decode(stored["hash"])
        rounds = int(stored.get("rounds", PBKDF2_ROUNDS))
    except (KeyError, ValueError, TypeError):
        return False
    digest = hashlib.pbkdf2_hmac("sha256", secret.encode("utf-8"), salt, rounds)
    return hmac.compare_digest(digest, expected)


def make_recovery_key() -> str:
    """A 20-character grouped key, e.g. ABCD-EFGH-JKLM-NPQR-STUV."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no look-alike characters
    raw = "".join(secrets.choice(alphabet) for _ in range(20))
    return "-".join(raw[i:i + 4] for i in range(0, 20, 4))


def normalise_key(key: str) -> str:
    return "".join(ch for ch in key.upper() if ch.isalnum())


class Config:
    """Thread-safe view over config.json plus in-memory unlock grants.

    Grants are deliberately never persisted: restarting AppLock re-locks
    everything.
    """

    def __init__(self, path: Path = CONFIG_FILE) -> None:
        self.path = path
        self.log_file = path.parent / "activity.log"
        self._lock = threading.RLock()
        self._data: Dict[str, Any] = {
            "version": 1,
            "pin": None,
            "recovery": None,
            "mail_password": "",      # DPAPI blob, never the plain password
            "apps": [],
            "settings": dict(DEFAULT_SETTINGS),
        }
        self._grants: Dict[str, float] = {}
        self.load()

    # ---------------------------------------------------------------- storage

    def load(self) -> None:
        with self._lock:
            if not self.path.exists():
                return
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return
            if not isinstance(raw, dict):
                return
            settings = dict(DEFAULT_SETTINGS)
            settings.update(raw.get("settings") or {})
            self._data = {
                "version": raw.get("version", 1),
                "pin": raw.get("pin"),
                "recovery": raw.get("recovery"),
                "mail_password": raw.get("mail_password", ""),
                "apps": [a for a in (raw.get("apps") or []) if isinstance(a, dict)],
                "settings": settings,
            }

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)

    # ------------------------------------------------------------ credentials

    @property
    def is_configured(self) -> bool:
        with self._lock:
            return bool(self._data.get("pin"))

    def set_pin(self, pin: str) -> None:
        with self._lock:
            self._data["pin"] = hash_secret(pin)
            self.save()

    def check_pin(self, pin: str) -> bool:
        with self._lock:
            return verify_secret(pin, self._data.get("pin"))

    def reset_recovery_key(self) -> str:
        """Generate, store (hashed) and return a fresh recovery key."""
        key = make_recovery_key()
        with self._lock:
            self._data["recovery"] = hash_secret(normalise_key(key))
            self.save()
        return key

    def check_recovery_key(self, key: str) -> bool:
        with self._lock:
            return verify_secret(normalise_key(key), self._data.get("recovery"))

    # ------------------------------------------------------------------ apps

    def apps(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [dict(a) for a in self._data["apps"]]

    def locked_exes(self) -> Dict[str, Dict[str, Any]]:
        """Map of lowercased exe name -> app entry, enabled entries only."""
        with self._lock:
            return {
                a["exe"].lower(): dict(a)
                for a in self._data["apps"]
                if a.get("exe") and a.get("enabled", True)
            }

    def add_app(self, exe: str, name: str = "", path: str = "") -> bool:
        exe = os.path.basename(exe).strip()
        if not exe:
            return False
        key = exe.lower()
        if key in BLOCKED_EXES:
            raise ValueError(f"{exe} is a protected system process and cannot be locked.")
        with self._lock:
            if any(a["exe"].lower() == key for a in self._data["apps"]):
                return False
            self._data["apps"].append({
                "exe": exe,
                "name": name or os.path.splitext(exe)[0].title(),
                "path": path,
                "enabled": True,
                "added": time.strftime("%Y-%m-%d %H:%M:%S"),
            })
            self._data["apps"].sort(key=lambda a: a["name"].lower())
            self.save()
        return True

    def remove_app(self, exe: str) -> None:
        key = exe.lower()
        with self._lock:
            self._data["apps"] = [a for a in self._data["apps"] if a["exe"].lower() != key]
            self.save()
        self.revoke(key)

    def set_app_enabled(self, exe: str, enabled: bool) -> None:
        key = exe.lower()
        with self._lock:
            for a in self._data["apps"]:
                if a["exe"].lower() == key:
                    a["enabled"] = enabled
            self.save()
        if not enabled:
            self.revoke(key)

    # -------------------------------------------------------------- settings

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._data["settings"].get(key, DEFAULT_SETTINGS.get(key, default))

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            self._data["settings"][key] = value
            self.save()

    # ---------------------------------------------------------------- grants

    def grant(self, exe: str, seconds: Optional[float] = None) -> None:
        """Allow `exe` to run freely for a while."""
        if seconds is None:
            seconds = float(self.get("grace_period", 300))
        with self._lock:
            self._grants[exe.lower()] = _now() + max(1.0, seconds)

    def revoke(self, exe: str) -> None:
        with self._lock:
            self._grants.pop(exe.lower(), None)

    def revoke_all(self) -> None:
        with self._lock:
            self._grants.clear()

    def is_granted(self, exe: str) -> bool:
        key = exe.lower()
        with self._lock:
            expiry = self._grants.get(key)
            if expiry is None:
                return False
            if expiry <= _now():
                del self._grants[key]
                return False
            return True

    def grant_expiry(self, exe: str) -> Optional[float]:
        with self._lock:
            return self._grants.get(exe.lower())

    def active_grants(self) -> Dict[str, float]:
        with self._lock:
            now = _now()
            return {k: v for k, v in self._grants.items() if v > now}

    # ---------------------------------------------------------- mail secret
    #
    # Unlike the PIN, this one has to be readable: Google needs the actual app
    # password. It is encrypted with the Windows user's DPAPI key, so lifting
    # config.json onto another machine yields nothing usable.

    def set_mail_password(self, password: str) -> bool:
        from . import dpapi
        password = "".join((password or "").split())
        if not password:
            with self._lock:
                self._data["mail_password"] = ""
                self.save()
            return True
        token = dpapi.protect(password)
        if token is None:
            return False
        with self._lock:
            self._data["mail_password"] = token
            self.save()
        return True

    def mail_password(self) -> str:
        from . import dpapi
        with self._lock:
            token = self._data.get("mail_password") or ""
        if not token:
            return ""
        return dpapi.unprotect(token) or ""

    def has_mail_password(self) -> bool:
        with self._lock:
            return bool(self._data.get("mail_password"))

    # ------------------------------------------------------------------- log

    def log(self, message: str) -> None:
        if not self.get("log_activity", True):
            return
        try:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y-%m-%d %H:%M:%S")
            with self.log_file.open("a", encoding="utf-8") as fh:
                fh.write(f"[{stamp}] {message}\n")
        except OSError:
            pass

    def read_log(self, lines: int = 200) -> List[str]:
        try:
            content = self.log_file.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return []
        return content[-lines:]

    def clear_log(self) -> None:
        try:
            self.log_file.unlink(missing_ok=True)
        except OSError:
            pass
