"""Remove AppLock from this computer.

Deliberately standalone: it reads config.json and verifies the PIN with nothing
but the standard library, so it still works after the third-party packages have
been removed or if the applock package itself is broken. psutil is used when
available for a tidier shutdown, but is not required.

Run it through uninstall.bat, or directly:

    python uninstall.py            normal, interactive
    python uninstall.py --yes      keep the PIN check, skip the y/n questions
"""

from __future__ import annotations

import base64
import getpass
import hashlib
import hmac
import json
import os
import re
import shutil
import subprocess
import sys
import winreg
from pathlib import Path
from typing import List, Optional

ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "AppLock"
CONFIG_FILE = DATA_DIR / "config.json"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "AppLock"
PACKAGES = ["psutil", "pystray", "Pillow"]

ASSUME_YES = "--yes" in sys.argv or "-y" in sys.argv

try:
    import psutil
except ImportError:
    psutil = None


# --------------------------------------------------------------------- output

def heading(text: str) -> None:
    print()
    print(text)
    print("-" * len(text))


def step(text: str) -> None:
    print(f"  {text}")


def ask(question: str, default: bool = True) -> bool:
    if ASSUME_YES:
        print(f"{question} [{'Y/n' if default else 'y/N'}] {'y' if default else 'n'}")
        return default
    suffix = "[Y/n]" if default else "[y/N]"
    while True:
        answer = input(f"{question} {suffix} ").strip().lower()
        if not answer:
            return default
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False


# ----------------------------------------------------------------- credentials

def read_config() -> Optional[dict]:
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def verify_secret(secret: str, stored: Optional[dict]) -> bool:
    """Same PBKDF2 check AppLock itself uses, reimplemented stdlib-only."""
    if not stored:
        return False
    try:
        salt = base64.b64decode(stored["salt"])
        expected = base64.b64decode(stored["hash"])
        rounds = int(stored.get("rounds", 240_000))
    except (KeyError, ValueError, TypeError):
        return False
    digest = hashlib.pbkdf2_hmac("sha256", secret.encode("utf-8"), salt, rounds)
    return hmac.compare_digest(digest, expected)


def read_secret(prompt: str) -> str:
    """Read a PIN without echoing it, falling back if there is no console."""
    try:
        return getpass.getpass(prompt)
    except Exception:
        # No console to read from (launched via pythonw, redirected input).
        # Echoing is worse than refusing to run, but not by much.
        return input(prompt)


def authorise(config: Optional[dict]) -> bool:
    """Uninstalling removes protection, so it costs a PIN -- like quitting does."""
    if not config or not config.get("pin"):
        return True

    heading("Confirm it is you")
    print("  Uninstalling removes your app protection, so AppLock asks for your")
    print("  PIN first. Your recovery key works here too.")
    print()

    for remaining in (3, 2, 1):
        try:
            entered = read_secret("  PIN or recovery key (not shown as you type): ")
        except (EOFError, KeyboardInterrupt):
            print()
            return False
        if verify_secret(entered, config.get("pin")):
            return True
        normalised = "".join(c for c in entered.upper() if c.isalnum())
        if verify_secret(normalised, config.get("recovery")):
            return True
        if remaining > 1:
            print(f"  Not correct. {remaining - 1} attempt(s) left.")

    print()
    print("  Too many wrong attempts. Nothing has been changed.")
    print()
    print("  Forgotten both? Delete this folder in File Explorer, then run")
    print("  this uninstaller again:")
    print(f"      {DATA_DIR}")
    return False


# -------------------------------------------------------------------- shutdown

def applock_processes() -> List["psutil.Process"]:
    if psutil is None:
        return []
    entry = str(ROOT / "main.py").lower()
    found = []
    for proc in psutil.process_iter(["pid", "name", "cmdline", "cwd"]):
        try:
            if proc.pid == os.getpid():
                continue
            name = (proc.info["name"] or "").lower()
            if name not in ("python.exe", "pythonw.exe", "applock.exe"):
                continue
            cmdline = " ".join(proc.info["cmdline"] or []).lower()
            if entry in cmdline:
                found.append(proc)
            elif "main.py" in cmdline and (proc.info["cwd"] or "").lower() == str(ROOT).lower():
                found.append(proc)
        except (psutil.Error, OSError):
            continue
    return found


def stop_applock() -> None:
    heading("Stopping AppLock")
    if psutil is None:
        # No psutil: blunt instrument. Anything AppLock had frozen stays frozen
        # until it is restarted, which is why this path warns.
        subprocess.run(["taskkill", "/F", "/IM", "pythonw.exe"],
                       capture_output=True, text=True)
        step("Closed any running Python windows (psutil was not available).")
        step("If a locked app seems stuck, restart it.")
        return

    running = applock_processes()
    if not running:
        step("AppLock was not running.")
        return

    for proc in running:
        try:
            proc.terminate()
        except (psutil.Error, OSError):
            pass
    gone, alive = psutil.wait_procs(running, timeout=5)
    for proc in alive:
        try:
            proc.kill()
        except (psutil.Error, OSError):
            pass
    psutil.wait_procs(alive, timeout=3)
    step(f"Stopped {len(running)} AppLock process(es).")


def frozen_journal() -> List[int]:
    """PIDs AppLock recorded as suspended, from its freeze journal."""
    try:
        raw = json.loads((DATA_DIR / "frozen.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    out = []
    for item in (raw.get("frozen") or []) if isinstance(raw, dict) else []:
        try:
            out.append(int(item["pid"]))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def release_frozen_apps(protected: List[str]) -> None:
    """Un-freeze anything AppLock was holding when it was stopped.

    A suspended process stays suspended after its suspender dies, so skipping
    this would leave a locked app frozen with no way to wake it. Both sources
    are checked: the freeze journal, and any stopped process whose program is
    on the protected list.
    """
    if psutil is None:
        return

    freed = 0
    for pid in frozen_journal():
        try:
            proc = psutil.Process(pid)
            if proc.status() == psutil.STATUS_STOPPED:
                proc.resume()
                freed += 1
        except (psutil.Error, OSError):
            continue

    wanted = {name.lower() for name in protected if name}
    for proc in psutil.process_iter(["name", "status"]):
        try:
            if (proc.info["name"] or "").lower() not in wanted:
                continue
            if proc.info["status"] != psutil.STATUS_STOPPED:
                continue
            proc.resume()
            freed += 1
        except (psutil.Error, OSError):
            continue

    if freed:
        step(f"Released {freed} app process(es) AppLock had frozen.")


# --------------------------------------------------------------------- removal

def remove_startup_entry() -> None:
    heading("Removing the Windows startup entry")
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, VALUE_NAME)
        step("Removed. AppLock will not start when you sign in.")
    except FileNotFoundError:
        step("There was no startup entry to remove.")
    except OSError as exc:
        step(f"Could not remove it: {exc}")
        step(r"Remove 'AppLock' by hand from HKCU\%s" % RUN_KEY)


def remove_data() -> None:
    heading("Removing your settings")
    if not DATA_DIR.exists():
        step("Nothing stored -- AppLock had not been set up.")
        return

    print(f"  This deletes {DATA_DIR}")
    print("  including your PIN, recovery key, locked-app list and activity log.")
    print()
    if not ask("  Delete it?", default=True):
        step("Kept. Your settings are still there if you reinstall.")
        return
    try:
        shutil.rmtree(DATA_DIR)
        step("Deleted.")
    except OSError as exc:
        step(f"Could not delete it: {exc}")
        step("Close anything using the folder and delete it in File Explorer.")


def package_dependents() -> dict:
    """For each of AppLock's packages, which other installed packages need it.

    psutil and Pillow in particular are depended on by all sorts of things --
    removing them to tidy up after AppLock would break unrelated projects.
    """
    dependents = {name: [] for name in PACKAGES}
    index = {name.lower(): name for name in PACKAGES}
    try:
        import importlib.metadata as md
    except ImportError:
        return dependents

    for dist in md.distributions():
        try:
            owner = (dist.metadata["Name"] or "").strip()
        except Exception:
            continue
        if not owner or owner.lower() in index:
            continue
        for raw in (dist.requires or []):
            dep = re.split(r"[\s\[<>=!;(~,]", raw, 1)[0].strip().lower()
            key = index.get(dep)
            if key and owner not in dependents[key]:
                dependents[key].append(owner)
    return dependents


def remove_packages() -> None:
    heading("Python packages")
    dependents = package_dependents()
    shared = {k: sorted(v) for k, v in dependents.items() if v}
    free = sorted(k for k, v in dependents.items() if not v)

    for name, users in shared.items():
        shown = ", ".join(users[:4]) + (", ..." if len(users) > 4 else "")
        step(f"Keeping {name} -- still needed by: {shown}")

    if not free:
        step("Every package AppLock used is shared with something else, so")
        step("nothing will be removed. Left installed.")
        return

    print()
    print(f"  Nothing else on this computer appears to need: {', '.join(free)}.")
    print("  Even so, removing them is optional and off by default.")
    print()
    if not ask("  Uninstall those?", default=False):
        step("Left installed.")
        return

    result = subprocess.run(
        [sys.executable, "-m", "pip", "uninstall", "-y", *free],
        capture_output=True, text=True,
    )
    step(f"Uninstalled {', '.join(free)}." if result.returncode == 0
         else "pip reported a problem; the packages may still be installed.")


# ------------------------------------------------------------------------ main

def main() -> int:
    print()
    print("=" * 62)
    print("  AppLock uninstaller")
    print("=" * 62)
    print()
    print("  This will stop AppLock, remove its startup entry, and delete")
    print("  its saved settings. Your own applications are not touched.")

    config = read_config()
    protected = [a.get("exe", "") for a in (config or {}).get("apps", [])
                 if isinstance(a, dict)]

    if not authorise(config):
        return 1

    if not ASSUME_YES:
        print()
        if not ask("  Continue with the uninstall?", default=True):
            print("\n  Cancelled. Nothing was changed.\n")
            return 1

    stop_applock()
    release_frozen_apps(protected)
    remove_startup_entry()
    remove_data()
    remove_packages()

    heading("Almost done")
    step("One last step, which has to be done by hand because this script")
    step("is running from inside the folder:")
    print()
    print(f"      Delete  {ROOT}")
    print()
    step("The tray icon may linger until you move the mouse over it.")
    print()
    print("  AppLock has been removed. Thanks for trying it.")
    print()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n\n  Cancelled. Nothing was changed.\n")
        raise SystemExit(1)
