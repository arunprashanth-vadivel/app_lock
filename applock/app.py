"""Wires everything together: Tk root, the watcher thread, and the tray icon."""

from __future__ import annotations

import atexit
import collections
import ctypes
import queue
import signal
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox
from typing import Optional

import pystray
from PIL import Image

from . import autostart
from . import theme as T
from .config import CONFIG_DIR, Config
from .gui import ManagerWindow
from .monitor import LockEvent, ProcessMonitor
from .prompt import LockPrompt, ask_pin, cooldown_remaining, set_new_pin
from .winicon import ensure_ico, shield_icon

MUTEX_NAME = "Global\\AppLock_SingleInstance_2f1a"
ERROR_ALREADY_EXISTS = 183

# A second launch drops this file; the running instance notices it in its
# pump loop and brings the manager up. Simpler and more robust than window
# hunting, and it works even when the manager is hidden in the tray.
SHOW_REQUEST = CONFIG_DIR / "show.request"


def already_running() -> bool:
    """Named mutex so a second launch does not fight the first one."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if not handle:
        return False
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        return True
    global _mutex_handle
    _mutex_handle = handle  # keep the handle alive for the process lifetime
    return False


_mutex_handle: Optional[int] = None


def request_show(timeout: float = 4.0) -> bool:
    """Ask the running instance to show itself. True if it answered."""
    try:
        SHOW_REQUEST.parent.mkdir(parents=True, exist_ok=True)
        SHOW_REQUEST.write_text(str(time.time()), encoding="utf-8")
    except OSError:
        return False

    deadline = time.time() + timeout
    while time.time() < deadline:
        if not SHOW_REQUEST.exists():   # consumed by the running instance
            return True
        time.sleep(0.1)
    try:
        SHOW_REQUEST.unlink(missing_ok=True)
    except OSError:
        pass
    return False


class AppLockApp:
    def __init__(self, start_hidden: bool = False) -> None:
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("AppLock")
        T.apply_theme(self.root)

        # A real .ico plus the AppUserModelID set in theme.py is what puts
        # AppLock's padlock on the taskbar instead of the Python logo.
        self._icon_file = ensure_ico(CONFIG_DIR / "applock.ico")
        if self._icon_file is not None:
            try:
                self.root.iconbitmap(default=str(self._icon_file))
            except tk.TclError:
                pass

        self.config_store = Config()
        self.monitor = ProcessMonitor(self.config_store)
        self.manager: Optional[ManagerWindow] = None
        self.tray: Optional[pystray.Icon] = None

        self._queue: "collections.deque[LockEvent]" = collections.deque()
        self._active_prompt: Optional[LockPrompt] = None
        self._shutting_down = False
        try:
            SHOW_REQUEST.unlink(missing_ok=True)   # ignore a stale one
        except OSError:
            pass

        # Belt and braces against leaving an app frozen. The watcher's on-disk
        # journal is what actually guarantees recovery; these two just make the
        # common exits tidy so recovery is rarely needed.
        atexit.register(self._release_on_exit)
        self._install_signal_handlers()

        self.root.protocol("WM_DELETE_WINDOW", lambda: None)

        if not self._first_run():
            raise SystemExit(0)

        autostart.sync_if_stale()
        self.config_store.set("autostart", autostart.is_enabled())

        self.monitor.start()
        self._start_tray()
        self.config_store.log("AppLock started")

        if not start_hidden:
            self.open_manager()
        self._pump()

    # ------------------------------------------------------------ first run

    def _first_run(self) -> bool:
        if self.config_store.is_configured:
            return True
        ok = set_new_pin(self.root, self.config_store, first_run=True)
        if not ok:
            messagebox.showinfo(
                "AppLock", "AppLock needs a PIN to protect anything. Exiting.")
        return ok

    # ------------------------------------------------------------- safe exit

    def _release_on_exit(self) -> None:
        """Resume anything still held. Runs on any orderly interpreter exit."""
        try:
            self.monitor.release_all()
        except Exception:
            pass

    def _install_signal_handlers(self) -> None:
        def handler(_signum, _frame):
            self.shutdown()

        for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
            sig = getattr(signal, name, None)
            if sig is None:
                continue
            try:
                signal.signal(sig, handler)
            except (ValueError, OSError):
                pass  # not the main thread, or not supported here

    # ---------------------------------------------------------------- pump

    def _pump(self) -> None:
        """Drain the watcher's queue on the Tk thread and show one prompt."""
        if self._shutting_down:
            return
        try:
            while True:
                self._queue.append(self.monitor.events.get_nowait())
        except queue.Empty:
            pass

        self._check_show_request()

        # The watcher can settle a challenge by itself (timeout, pause, the app
        # being unprotected). Do not leave its prompt stranded on screen.
        prompt = self._active_prompt
        if prompt is not None and not self.monitor.has_pending(prompt.exe):
            prompt.close_unanswered()

        self._show_next()
        self.root.after(150, self._pump)

    def _check_show_request(self) -> None:
        """Someone launched AppLock again -- bring the manager up for them."""
        try:
            if not SHOW_REQUEST.exists():
                return
            SHOW_REQUEST.unlink(missing_ok=True)
        except OSError:
            return
        self.open_manager()

    def _show_next(self) -> None:
        if self._active_prompt is not None or not self._queue:
            return
        event = self._queue.popleft()
        if not self.monitor.has_pending(event.exe):
            return  # decided already (protection paused, app removed, ...)

        if cooldown_remaining() > 0:
            self.monitor.deny(event.exe, "cooldown active")
            return

        self._active_prompt = LockPrompt(
            self.root, self.config_store, event.exe, event.name, event.path,
            self._on_prompt_result,
        )

    def _on_prompt_result(self, exe: str, approved: bool, reason: str) -> None:
        self._active_prompt = None
        if approved:
            self.monitor.approve(exe)
        else:
            self.monitor.deny(exe, reason)
        self.refresh_tray()
        self.root.after(80, self._show_next)

    # ----------------------------------------------------------------- tray

    def _tray_image(self) -> Image.Image:
        return shield_icon(64, locked=not self.monitor.paused)

    def _menu(self) -> pystray.Menu:
        def paused_text(_item) -> str:
            return "Resume protection" if self.monitor.paused else "Pause protection"

        return pystray.Menu(
            pystray.MenuItem("Open AppLock", lambda: self._call(self.open_manager),
                             default=True),
            pystray.MenuItem("Lock everything now",
                             lambda: self._call(self.lock_everything)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(paused_text, lambda: self._call(self.toggle_pause)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit AppLock", lambda: self._call(self.quit)),
        )

    def _start_tray(self) -> None:
        self.tray = pystray.Icon("AppLock", self._tray_image(), "AppLock", self._menu())
        threading.Thread(target=self.tray.run, name="AppLockTray", daemon=True).start()

    def refresh_tray(self) -> None:
        if not self.tray:
            return
        try:
            self.tray.icon = self._tray_image()
            self.tray.title = ("AppLock – paused" if self.monitor.paused
                               else "AppLock – protecting "
                                    f"{len(self.config_store.apps())} apps")
            self.tray.update_menu()
        except Exception:
            pass

    def _call(self, func) -> None:
        """Run a tray-menu action on the Tk thread."""
        try:
            self.root.after(0, func)
        except RuntimeError:
            pass

    # -------------------------------------------------------------- actions

    def open_manager(self) -> None:
        if self.manager is None or not self.manager.winfo_exists():
            self.manager = ManagerWindow(self.root, self.config_store,
                                         self.monitor, self)
        self.manager.show()

    def lock_everything(self) -> None:
        self.config_store.revoke_all()
        self.config_store.log("All apps re-locked from the tray")
        self.refresh_tray()

    def toggle_pause(self) -> None:
        if self.monitor.paused:
            self.monitor.unpause()
            self.config_store.log("Protection resumed")
        else:
            if not ask_pin(self.root, self.config_store, "Pause protection",
                           "Enter your PIN to stop locking apps."):
                return
            self.monitor.pause()
            self.config_store.log("Protection paused")
        self.refresh_tray()

    def quit(self) -> None:
        if not ask_pin(self.root, self.config_store, "Quit AppLock",
                       "Enter your PIN to shut protection down."):
            return
        self.shutdown()

    def shutdown(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True
        self.config_store.log("AppLock stopped")
        self.monitor.stop()
        if self.tray:
            try:
                self.tray.stop()
            except Exception:
                pass
        try:
            self.root.quit()
            self.root.destroy()
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ run

    def run(self) -> None:
        try:
            self.root.mainloop()
        except KeyboardInterrupt:
            self.shutdown()


def main(argv: Optional[list] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if already_running():
        if request_show():
            return 0                      # the running copy opened its window
        root = tk.Tk()
        root.withdraw()
        messagebox.showwarning(
            "AppLock",
            "AppLock is already running, but it is not responding.\n\n"
            "It may be waiting on a dialog hidden behind another window. "
            "Check the padlock in your system tray, or end the AppLock "
            "process in Task Manager and start it again.",
        )
        root.destroy()
        return 1
    app = AppLockApp(start_hidden="--tray" in argv)
    app.run()
    return 0
