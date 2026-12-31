"""Start-with-Windows support via the per-user Run key (no admin needed)."""

from __future__ import annotations

import os
import sys
import winreg
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "AppLock"


def launch_command() -> str:
    """The command Windows should run at logon, quoted for the registry."""
    if getattr(sys, "frozen", False):  # built with PyInstaller
        return f'"{sys.executable}"'

    interpreter = Path(sys.executable)
    # pythonw.exe keeps the console window from flashing at logon.
    windowless = interpreter.with_name("pythonw.exe")
    if windowless.exists():
        interpreter = windowless

    entry = Path(__file__).resolve().parent.parent / "main.py"
    return f'"{interpreter}" "{entry}" --tray'


def is_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return bool(value)
    except OSError:
        return False


def enable() -> bool:
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                                winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, launch_command())
        return True
    except OSError:
        return False


def disable() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, VALUE_NAME)
        return True
    except FileNotFoundError:
        return True
    except OSError:
        return False


def apply(enabled: bool) -> bool:
    return enable() if enabled else disable()


def sync_if_stale() -> None:
    """Refresh the stored command if the interpreter or path moved."""
    if not is_enabled():
        return
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            current, _ = winreg.QueryValueEx(key, VALUE_NAME)
    except OSError:
        return
    if os.path.normcase(current) != os.path.normcase(launch_command()):
        enable()
