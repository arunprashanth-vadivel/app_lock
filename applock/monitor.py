"""The watcher that stands between a protected app and the screen.

A background thread polls the process table. The moment a process whose
executable is on the protected list appears, every one of its threads is
suspended -- before it can paint a window -- and a challenge is handed to the
UI thread through a queue. The UI answers with approve() or deny(), which
resumes the process or kills its whole tree.
"""

from __future__ import annotations

import ctypes
import json
import os
import queue
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set

import psutil

from .config import Config

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_ENUM_PROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

# A challenge nobody answers is resolved by closing the app, so a suspended
# process can never sit frozen indefinitely while AppLock is running.
STALE_PENDING_SECONDS = 600.0
# How often to look for suspended processes that nothing is waiting on. This
# is only a backstop -- the on-disk journal is the real guarantee -- and
# Process.status() is expensive on Windows, so it runs rarely and only over
# processes that are actually protected.
SWEEP_INTERVAL = 8.0


SW_SHOWMINNOACTIVE = 7
SW_RESTORE = 9

_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.SetForegroundWindow.argtypes = [wintypes.HWND]
_user32.IsIconic.argtypes = [wintypes.HWND]
_user32.IsIconic.restype = wintypes.BOOL


def window_pid(hwnd) -> int:
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def windows_for_pid(pid: int) -> List[int]:
    """Visible, titled top-level windows belonging to one process."""
    out: List[int] = []

    def callback(hwnd, _lparam) -> bool:
        if (window_pid(hwnd) == pid and _user32.IsWindowVisible(hwnd)
                and _user32.GetWindowTextLengthW(hwnd) > 0):
            out.append(hwnd)
        return True

    try:
        _user32.EnumWindows(_ENUM_PROC(callback), 0)
    except OSError:
        pass
    return out


def minimize_windows(hwnds) -> None:
    """Put windows out of sight. Async so a busy app cannot block the watcher."""
    for hwnd in hwnds or ():
        try:
            _user32.ShowWindowAsync(hwnd, SW_SHOWMINNOACTIVE)
        except OSError:
            pass


def restore_windows(hwnds) -> None:
    for hwnd in hwnds or ():
        try:
            _user32.ShowWindowAsync(hwnd, SW_RESTORE)
        except OSError:
            pass
    if hwnds:
        try:
            _user32.SetForegroundWindow(hwnds[0])
        except OSError:
            pass


def windowed_pids() -> Set[int]:
    """PIDs that own a visible, titled top-level window.

    Lets the app picker show things the user can actually see, instead of the
    hundred background helpers that share the process table with them.
    """
    pids: Set[int] = set()

    def callback(hwnd, _lparam) -> bool:
        if _user32.IsWindowVisible(hwnd) and _user32.GetWindowTextLengthW(hwnd) > 0:
            pid = wintypes.DWORD()
            _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value:
                pids.add(pid.value)
        return True

    try:
        _user32.EnumWindows(_ENUM_PROC(callback), 0)
    except OSError:
        pass
    return pids


@dataclass
class LockEvent:
    """One pending challenge, covering every process of a single executable."""

    exe: str
    name: str
    path: str = ""
    procs: List[psutil.Process] = field(default_factory=list)
    created: float = field(default_factory=time.time)
    # "launch": the app was starting, and is held suspended. Refusing kills it.
    # "focus":  the app was already running and the user switched to it. Its
    #           windows are minimised instead, so refusing loses no work.
    origin: str = "launch"
    hwnds: List[int] = field(default_factory=list)


class ProcessMonitor(threading.Thread):
    daemon = True

    def __init__(self, config: Config) -> None:
        super().__init__(name="AppLockMonitor", daemon=True)
        self.config = config
        self.events: "queue.Queue[LockEvent]" = queue.Queue()

        self._stop = threading.Event()
        self._paused = threading.Event()
        self._lock = threading.RLock()

        self._known: Dict[int, float] = {}          # pid -> create_time
        self._pending: Dict[str, LockEvent] = {}    # exe -> challenge in flight
        self._seen_alive: Set[str] = set()          # exes seen running under a grant
        self._own_pids = self._self_pids()

        self.blocked_count = 0
        self.unlock_count = 0
        self.last_error: Optional[str] = None

        # pid -> create_time for every process we currently hold suspended
        self._frozen: Dict[int, float] = {}
        self._frozen_path = config.path.parent / "frozen.json"
        self._last_sweep = 0.0
        self._last_foreground = (0, False)   # (hwnd, minimised)

        if not config.get("lock_already_running", True):
            # Treat whatever is already open as pre-approved for this session.
            self._known = self._snapshot()

        # Undo any freeze a previous AppLock died holding, before doing anything
        # else. Without this a force-kill would strand an app suspended.
        self.recover_frozen()

    # ------------------------------------------------------------- lifecycle

    def stop(self) -> None:
        self._stop.set()
        self.release_all()
        with self._lock:
            self._frozen.clear()
            self._journal_flush()

    def pause(self) -> None:
        """Stop intercepting, and let anything currently held go through."""
        self._paused.set()
        self.release_all()

    def unpause(self) -> None:
        self._known = self._snapshot()
        self._paused.clear()

    @property
    def paused(self) -> bool:
        return self._paused.is_set()

    # ------------------------------------------------------------------ loop

    def run(self) -> None:
        while not self._stop.is_set():
            interval = float(self.config.get("scan_interval", 0.25))
            if not self._paused.is_set():
                try:
                    self._scan()
                except Exception as exc:  # a scan must never kill the thread
                    self.last_error = f"{type(exc).__name__}: {exc}"
            self._stop.wait(max(0.05, interval))

    def _self_pids(self) -> Set[int]:
        pids = {os.getpid()}
        try:
            me = psutil.Process()
            pids.update(p.pid for p in me.children(recursive=True))
            if me.ppid():
                pids.add(me.ppid())
        except psutil.Error:
            pass
        return pids

    def _snapshot(self) -> Dict[int, float]:
        snap: Dict[int, float] = {}
        for proc in psutil.process_iter(["pid", "create_time"]):
            try:
                snap[proc.info["pid"]] = proc.info["create_time"] or 0.0
            except (psutil.Error, KeyError, TypeError):
                continue
        return snap

    # ---------------------------------------------------------- freeze journal
    #
    # A suspension outlives whoever applied it: if AppLock is force-killed while
    # holding an app frozen, Windows keeps that app frozen with nothing left to
    # wake it. So every suspend is recorded on disk, and the next AppLock start
    # undoes whatever the last one died holding.

    def _journal_load(self):
        try:
            raw = json.loads(self._frozen_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        out: Dict[int, float] = {}
        for item in (raw.get("frozen") or []) if isinstance(raw, dict) else []:
            try:
                out[int(item["pid"])] = float(item["created"])
            except (KeyError, TypeError, ValueError):
                continue
        return out

    def _journal_flush(self) -> None:
        try:
            self._frozen_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {"frozen": [{"pid": pid, "created": created}
                                  for pid, created in self._frozen.items()]}
            tmp = self._frozen_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload), encoding="utf-8")
            os.replace(tmp, self._frozen_path)
        except OSError:
            pass  # the periodic sweep is the backstop if this ever fails

    def _journal_mark(self, proc: psutil.Process) -> None:
        try:
            created = proc.create_time()
        except (psutil.Error, OSError):
            created = 0.0
        with self._lock:
            self._frozen[proc.pid] = created
            self._journal_flush()

    def _journal_unmark(self, *pids: int) -> None:
        with self._lock:
            if any(self._frozen.pop(pid, None) is not None for pid in list(pids)):
                self._journal_flush()

    def recover_frozen(self) -> int:
        """Resume anything a previous AppLock left suspended when it died."""
        freed = 0
        for pid, created in self._journal_load().items():
            try:
                proc = psutil.Process(pid)
                if created and abs(proc.create_time() - created) > 1.0:
                    continue  # pid was recycled, this is somebody else now
                if proc.status() == psutil.STATUS_STOPPED:
                    proc.resume()
                    freed += 1
            except (psutil.Error, OSError):
                continue
        with self._lock:
            self._frozen.clear()
            self._journal_flush()
        if freed:
            self.config.log(
                f"Released {freed} app process(es) left frozen by a previous "
                f"AppLock shutdown"
            )
        return freed

    def _sweep_orphans(self, candidates: List[psutil.Process]) -> None:
        """Backstop for a frozen process that nothing is waiting on.

        Only reachable if a journal write failed, or AppLock died in the gap
        between suspending a process and recording it. Resuming a process that
        some other tool suspended is possible here, and is the lesser problem.

        `candidates` is only the protected processes, gathered by the caller
        during its own pass. Asking psutil for status() across every process on
        the machine costs seconds on Windows -- it has to open each one -- so
        this deliberately never does that.
        """
        now = time.time()
        if now - self._last_sweep < SWEEP_INTERVAL:
            return
        self._last_sweep = now
        if not candidates:
            return

        with self._lock:
            guarded = {p.pid for ev in self._pending.values() for p in ev.procs}

        for proc in candidates:
            try:
                if proc.pid in guarded:
                    continue
                if proc.status() != psutil.STATUS_STOPPED:
                    continue
                proc.resume()
                self._journal_unmark(proc.pid)
                self.config.log(f"Released orphaned frozen process "
                                f"{proc.name()} (pid {proc.pid})")
            except (psutil.Error, OSError):
                continue

    def _check_foreground(self, locked: Dict[str, Dict]) -> None:
        """Challenge a locked app the user switches to, not just one launching.

        Without this, unlocking an app once and minimising it rather than
        closing it leaves a way back in with no PIN.
        """
        if not self.config.get("lock_on_focus", True):
            return
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            return
        # Track minimised-ness too, not just the handle: Windows keeps
        # reporting a window as the foreground one after it is minimised, so
        # the handle alone never changes and a restore would look like "the
        # user never left".
        iconic = bool(_user32.IsIconic(hwnd))
        state = (int(hwnd), iconic)
        previous, self._last_foreground = self._last_foreground, state

        pid = window_pid(hwnd)
        if not pid or pid in self._own_pids:
            return
        try:
            proc = psutil.Process(pid)
            name = (proc.name() or "").lower()
        except (psutil.Error, OSError):
            return
        if name not in locked:
            return

        if self.has_pending(name):
            # A prompt is already up for it; just keep it out of sight.
            minimize_windows(windows_for_pid(pid))
            return
        if self.config.is_granted(name):
            return
        if iconic:
            return          # minimised: there is nothing on screen to protect
        if state == previous:
            return          # never interrupt an app the user has not left
        self._challenge_focus(proc, name, locked[name], pid)

    def _challenge_focus(self, proc: psutil.Process, exe: str,
                         entry: Dict, pid: int) -> None:
        hwnds = windows_for_pid(pid)
        minimize_windows(hwnds)

        path = entry.get("path") or ""
        if not path:
            try:
                path = proc.exe() or ""
            except (psutil.Error, OSError):
                path = ""

        with self._lock:
            if exe in self._pending:
                return
            event = LockEvent(
                exe=exe,
                name=entry.get("name") or exe,
                path=path,
                procs=[],          # deliberately empty: this app is never killed
                hwnds=hwnds,
                origin="focus",
            )
            self._pending[exe] = event

        self.blocked_count += 1
        self.config.log(f"Locked {event.name} on switching to it")
        self.events.put(event)

    def hide_windows(self, exe: str) -> int:
        """Minimise every window of an app -- what 'Lock now' should feel like."""
        exe = exe.lower()
        hidden = 0
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                if (proc.info["name"] or "").lower() != exe:
                    continue
                hwnds = windows_for_pid(proc.info["pid"])
            except (psutil.Error, OSError, KeyError, TypeError):
                continue
            if hwnds:
                minimize_windows(hwnds)
                hidden += len(hwnds)
        return hidden

    def _expire_stale_pending(self) -> None:
        """Never leave an app frozen just because nobody answered the prompt."""
        cutoff = time.time() - STALE_PENDING_SECONDS
        with self._lock:
            stale = [exe for exe, ev in self._pending.items() if ev.created < cutoff]
        for exe in stale:
            self.deny(exe, "no answer within 10 minutes")

    def _scan(self) -> None:
        locked = self.config.locked_exes()
        current: Dict[int, float] = {}
        alive_exes: Set[str] = set()
        # Protected processes, collected here so the sweep does not need a
        # second pass over the process table.
        candidates: List[psutil.Process] = []

        for proc in psutil.process_iter(["pid", "name", "create_time"]):
            try:
                pid = proc.info["pid"]
                name = (proc.info["name"] or "").lower()
                created = proc.info["create_time"] or 0.0
            except (psutil.Error, KeyError, TypeError):
                continue

            current[pid] = created
            if name in locked:
                alive_exes.add(name)
                if pid not in self._own_pids:
                    candidates.append(proc)

            if pid in self._own_pids or name not in locked:
                continue

            previous = self._known.get(pid)
            is_new = previous is None or abs(previous - created) > 0.5  # pid reuse
            if not is_new:
                continue
            if self.config.is_granted(name):
                continue
            self._intercept(proc, name, locked[name])

        self._known = current
        self._check_foreground(locked)
        self._expire_grants(alive_exes)
        self._expire_stale_pending()
        self._sweep_orphans(candidates)

    def _expire_grants(self, alive_exes: Set[str]) -> None:
        """Re-lock an app as soon as its last window is gone."""
        if not self.config.get("relock_on_close", True):
            self._seen_alive.clear()
            return
        for exe in list(self.config.active_grants()):
            if exe in alive_exes:
                self._seen_alive.add(exe)
            elif exe in self._seen_alive:
                self._seen_alive.discard(exe)
                self.config.revoke(exe)
                self.config.log(f"Re-locked {exe} (all instances closed)")

    # ------------------------------------------------------------ intercept

    def _intercept(self, proc: psutil.Process, exe: str, entry: Dict) -> None:
        try:
            proc.suspend()
        except psutil.NoSuchProcess:
            return
        except (psutil.AccessDenied, psutil.Error) as exc:
            # Usually an elevated target. Still challenge: a denial will try to
            # kill it, and the user at least gets told.
            self.last_error = f"Could not suspend {exe}: {exc}"
            self.config.log(f"WARNING could not suspend {exe} (pid {proc.pid}): {exc}")
        else:
            # Recorded before the prompt goes up, so a crash here is recoverable.
            self._journal_mark(proc)

        path = entry.get("path") or ""
        if not path:
            try:
                path = proc.exe() or ""
            except (psutil.Error, OSError):
                path = ""

        with self._lock:
            event = self._pending.get(exe)
            if event is not None:
                # A challenge for this app is already on screen; park the extra
                # process (Chrome and friends spawn a dozen) under it.
                event.procs.append(proc)
                return
            event = LockEvent(
                exe=exe,
                name=entry.get("name") or exe,
                path=path,
                procs=[proc],
            )
            self._pending[exe] = event

        self.blocked_count += 1
        self.config.log(f"Blocked launch of {entry.get('name') or exe} (pid {proc.pid})")
        self.events.put(event)

    # ------------------------------------------------------------- decisions

    def approve(self, exe: str, seconds: Optional[float] = None) -> None:
        """PIN accepted: let the app run."""
        exe = exe.lower()
        self.config.grant(exe, seconds)
        with self._lock:
            event = self._pending.pop(exe, None)
        self._seen_alive.add(exe)
        self.unlock_count += 1
        if event:
            for proc in event.procs:
                self._resume(proc)
            if event.hwnds:
                restore_windows(event.hwnds)
            self.config.log(f"Unlocked {event.name}")

    def deny(self, exe: str, reason: str = "cancelled") -> None:
        """PIN refused or dialog dismissed: tear the app down."""
        exe = exe.lower()
        with self._lock:
            event = self._pending.pop(exe, None)
        if not event:
            return
        if event.origin == "focus":
            # It was already open, so refusing hides it rather than closing it.
            # Killing here would throw away whatever the user had unsaved.
            minimize_windows(event.hwnds)
            for proc in event.procs:
                self._resume(proc)
            self.config.log(f"Kept {event.name} locked ({reason})")
            return
        for proc in event.procs:
            self._kill_tree(proc)
        self.config.log(f"Denied {event.name} ({reason})")

    def release_all(self) -> None:
        """Resume everything held, without granting anything."""
        with self._lock:
            pending = list(self._pending.values())
            self._pending.clear()
        for event in pending:
            for proc in event.procs:
                self._resume(proc)

    def has_pending(self, exe: str) -> bool:
        with self._lock:
            return exe.lower() in self._pending

    # ---------------------------------------------------------------- helpers

    def _resume(self, proc: psutil.Process) -> None:
        try:
            proc.resume()
        except (psutil.Error, OSError):
            pass
        self._journal_unmark(proc.pid)

    @staticmethod
    def _children(proc: psutil.Process) -> List[psutil.Process]:
        try:
            return proc.children(recursive=True)
        except (psutil.Error, OSError):
            return []

    def _kill_tree(self, proc: psutil.Process) -> None:
        targets = self._children(proc) + [proc]
        for target in targets:
            # A suspended process ignores WM_CLOSE, so resume then kill.
            try:
                target.resume()
            except (psutil.Error, OSError):
                pass
            try:
                target.kill()
            except psutil.NoSuchProcess:
                continue
            except (psutil.AccessDenied, psutil.Error) as exc:
                self.last_error = f"Could not close pid {target.pid}: {exc}"
        self._journal_unmark(*[t.pid for t in targets])
        psutil.wait_procs(targets, timeout=2)

    # ------------------------------------------------------------ inspection

    def running_apps(self, windowed_only: bool = True) -> List[Dict[str, str]]:
        """Distinct user applications, for the 'pick a running app' list."""
        visible = windowed_pids() if windowed_only else set()
        seen: Dict[str, Dict[str, str]] = {}
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                name = proc.info["name"] or ""
                if not name.lower().endswith(".exe"):
                    continue
                if windowed_only and proc.info["pid"] not in visible:
                    continue
                key = name.lower()
                if key in seen:
                    continue
            except (psutil.Error, OSError, KeyError, TypeError):
                continue

            # The full path is only wanted for the icon. Apps running as
            # administrator refuse it, so a failure here must not drop the app
            # from the list -- it just falls back to a lettered tile.
            try:
                path = proc.exe() or ""
            except (psutil.Error, OSError):
                path = ""

            seen[key] = {
                "exe": name,
                "path": path,
                "name": os.path.splitext(name)[0],
            }
        return sorted(seen.values(), key=lambda a: a["name"].lower())

    def is_running(self, exe: str) -> bool:
        exe = exe.lower()
        for proc in psutil.process_iter(["name"]):
            try:
                if (proc.info["name"] or "").lower() == exe:
                    return True
            except (psutil.Error, KeyError, TypeError):
                continue
        return False

    def close_running(self, exe: str) -> int:
        """Close every instance of an app -- used right after locking it."""
        exe = exe.lower()
        victims = []
        for proc in psutil.process_iter(["name"]):
            try:
                if (proc.info["name"] or "").lower() == exe:
                    victims.append(proc)
            except (psutil.Error, KeyError, TypeError):
                continue
        for proc in victims:
            self._kill_tree(proc)
        return len(victims)
