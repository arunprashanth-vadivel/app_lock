"""PIN dialogs: the lock screen, first-run setup, and PIN changes."""

from __future__ import annotations

import time
import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional

from PIL import ImageTk

from . import intruder
from . import theme as T
from .theme import dark_titlebar
from .config import Config
from .winicon import app_image, shield_icon

# Shared across dialogs so closing and reopening a prompt cannot reset the
# brute-force cooldown.
_lockout_until: float = 0.0


def cooldown_remaining() -> int:
    return max(0, int(round(_lockout_until - time.time())))


def _start_cooldown(seconds: float) -> None:
    global _lockout_until
    _lockout_until = time.time() + seconds


def _raise_alert(config: Config, where: str, attempts: int,
                 already_sent: bool) -> bool:
    """Photograph and email a wrong PIN, at most once per prompt.

    Returns whether an alert has now been raised. Everything happens on a
    background thread -- the person at the keyboard should see no pause that
    would tell them a camera just went off.
    """
    if already_sent or not config.get("alerts_enabled", False):
        return already_sent
    try:
        threshold = max(1, int(config.get("alert_after_attempts", 1)))
    except (TypeError, ValueError):
        threshold = 1
    if attempts < threshold:
        return False
    intruder.report_failure(config, where, attempts)
    return True


class _PinPad(ttk.Frame):
    """Optional on-screen keypad; typing on the keyboard works regardless."""

    def __init__(self, parent: tk.Misc, on_digit: Callable[[str], None],
                 on_back: Callable[[], None], on_clear: Callable[[], None]) -> None:
        super().__init__(parent)
        keys = [("1", "2", "3"), ("4", "5", "6"), ("7", "8", "9"), ("C", "0", "<")]
        for r, row in enumerate(keys):
            for c, key in enumerate(row):
                if key == "C":
                    cmd, label = on_clear, "clear"
                elif key == "<":
                    cmd, label = on_back, "⌫"
                else:
                    cmd, label = (lambda k=key: on_digit(k)), key
                btn = tk.Button(
                    self, text=label, command=cmd, width=4,
                    font=(T.FONT, 13) if key not in "C<" else (T.FONT, 9),
                    bg=T.SURFACE_ALT, fg=T.TEXT, activebackground=T.HOVER,
                    activeforeground=T.TEXT, relief="flat", bd=0,
                    highlightthickness=0, cursor="hand2",
                )
                btn.grid(row=r, column=c, padx=T.px(5), pady=T.px(5), ipady=T.px(7), sticky="nsew")
        for c in range(3):
            self.columnconfigure(c, weight=1)


class _PinWindowBase(tk.Toplevel):
    """Common chrome: dark surface, centred, top-most, no resize."""

    def __init__(self, master: tk.Misc, title: str, width: int, height: int,
                 topmost: bool = True) -> None:
        super().__init__(master)
        self.title(title)
        self.configure(bg=T.BG)
        self.resizable(False, False)
        self._images: list = []
        try:
            self.attributes("-toolwindow", True)
        except tk.TclError:
            pass
        if topmost:
            self.attributes("-topmost", True)
        T.centre(self, width, height)
        icon = ImageTk.PhotoImage(shield_icon(32))
        self._images.append(icon)
        try:
            self.iconphoto(False, icon)
        except tk.TclError:
            pass
        dark_titlebar(self)

    def shake(self) -> None:
        geo = self.geometry()
        try:
            size, x, y = geo.split("+")[0], int(geo.split("+")[1]), int(geo.split("+")[2])
        except (IndexError, ValueError):
            return
        offsets = [10, -10, 8, -8, 5, -5, 0]

        def step(i: int = 0) -> None:
            if i >= len(offsets) or not self.winfo_exists():
                return
            self.geometry(f"{size}+{x + offsets[i]}+{y}")
            self.after(28, step, i + 1)

        step()

    def keep_focus(self) -> None:
        """Make sure the dialog is on screen and has the keyboard.

        The deiconify is a safety net: a dialog that ends up withdrawn while
        holding a grab makes the whole app look frozen, so never trust that it
        is mapped -- insist on it.
        """
        if not self.winfo_exists():
            return
        try:
            if self.state() != "normal":
                self.deiconify()
            self.lift()
            self.focus_force()
        except tk.TclError:
            pass


class LockPrompt(_PinWindowBase):
    """Shown when a protected app tries to start. Approve or the app dies."""

    def __init__(self, master: tk.Misc, config: Config, exe: str, name: str,
                 path: str,
                 on_result: Callable[[str, bool, str], None]) -> None:
        super().__init__(master, f"{name} is locked", 380, 600)
        self.config_store = config
        self.exe = exe
        self.app_name = name
        self.on_result = on_result
        self._answered = False
        self._attempts = 0
        self._alerted = False
        self._countdown_job: Optional[str] = None

        self.protocol("WM_DELETE_WINDOW", lambda: self._finish(False, "dismissed"))
        self._build(path)
        self.after(50, self.keep_focus)
        self.after(120, self.entry.focus_set)
        self._refresh_cooldown()

    # ------------------------------------------------------------------- ui

    def _build(self, path: str) -> None:
        wrap = ttk.Frame(self, padding=(28, 26, 28, 22))
        wrap.pack(fill="both", expand=True)

        badge = ImageTk.PhotoImage(app_image(path, self.app_name, T.px(64)))
        self._images.append(badge)
        tk.Label(wrap, image=badge, bg=T.BG).pack()

        ttk.Label(wrap, text=self.app_name, style="Title.TLabel").pack(pady=(14, 2))
        ttk.Label(wrap, text="This app is locked. Enter your PIN to open it.",
                  style="Muted.TLabel", wraplength=T.px(310), justify="center").pack()

        self.var = tk.StringVar()
        self.entry = ttk.Entry(wrap, textvariable=self.var, show="●",
                               justify="center", font=T.F_PIN, width=14)
        self.entry.pack(pady=(20, 6), ipady=T.px(5))
        self.entry.bind("<Return>", lambda _e: self._submit())
        self.entry.bind("<Escape>", lambda _e: self._finish(False, "dismissed"))

        self.message = ttk.Label(wrap, text="", style="Danger.TLabel")
        self.message.pack(pady=(0, 8))

        self.pad = _PinPad(wrap, self._type, self._backspace, lambda: self.var.set(""))
        self.pad.pack(fill="x", pady=(2, 12))

        self.unlock_btn = ttk.Button(wrap, text="Unlock", style="Accent.TButton",
                                     command=self._submit)
        self.unlock_btn.pack(fill="x")

        row = ttk.Frame(wrap)
        row.pack(fill="x", pady=(10, 0))
        ttk.Button(row, text="Cancel", style="Link.TButton",
                   command=lambda: self._finish(False, "cancelled")).pack(side="left")
        ttk.Button(row, text="Forgot PIN?", style="Link.TButton",
                   command=self._recover).pack(side="right")

    def _type(self, digit: str) -> None:
        self.var.set(self.var.get() + digit)
        self.entry.icursor("end")

    def _backspace(self) -> None:
        self.var.set(self.var.get()[:-1])

    # -------------------------------------------------------------- cooldown

    def _refresh_cooldown(self) -> None:
        if self._answered or not self.winfo_exists():
            return
        remaining = cooldown_remaining()
        if remaining > 0:
            self.entry.state(["disabled"])
            self.unlock_btn.state(["disabled"])
            self.message.configure(
                text=f"Too many failed attempts. Try again in {remaining}s.",
                style="Danger.TLabel",
            )
            self._countdown_job = self.after(1000, self._refresh_cooldown)
        else:
            self.entry.state(["!disabled"])
            self.unlock_btn.state(["!disabled"])
            if self.message.cget("text").startswith("Too many"):
                self.message.configure(text="")
            self._countdown_job = None

    # ---------------------------------------------------------------- submit

    def _submit(self) -> None:
        if self._answered or cooldown_remaining() > 0:
            return
        pin = self.var.get()
        if not pin:
            return
        if self.config_store.check_pin(pin):
            self._finish(True, "pin accepted")
            return

        self._attempts += 1
        self.var.set("")
        self.shake()
        self._alerted = _raise_alert(self.config_store, self.app_name,
                                     self._attempts, self._alerted)
        limit = int(self.config_store.get("max_attempts", 3))
        left = limit - self._attempts
        if left <= 0:
            _start_cooldown(float(self.config_store.get("lockout_seconds", 30)))
            self.config_store.log(
                f"Too many failed PIN attempts for {self.app_name} - app closed"
            )
            self._finish(False, "too many attempts")
            return
        self.message.configure(
            text=f"Incorrect PIN. {left} attempt{'s' if left != 1 else ''} left.",
            style="Danger.TLabel",
        )

    def _recover(self) -> None:
        if recover_with_key(self, self.config_store):
            self._finish(True, "recovery key")

    def close_unanswered(self, reason: str = "resolved without an answer") -> None:
        """Take the prompt down because the challenge was settled elsewhere.

        Used when the watcher resolves a challenge on its own -- a timeout,
        protection being paused, the app being unprotected -- so a prompt for
        an app that no longer exists cannot linger on screen.
        """
        self._finish(False, reason)

    def _finish(self, approved: bool, reason: str) -> None:
        if self._answered:
            return
        self._answered = True
        if self._countdown_job:
            try:
                self.after_cancel(self._countdown_job)
            except tk.TclError:
                pass
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()
        self.on_result(self.exe, approved, reason)


class _ModalPin(_PinWindowBase):
    """Blocking 'prove it is you' dialog used before sensitive actions."""

    def __init__(self, master: tk.Misc, config: Config, title: str,
                 subtitle: str, allow_recovery: bool = True) -> None:
        super().__init__(master, title, 360, 330)
        self.config_store = config
        self.result = False
        self._attempts = 0
        self._alerted = False
        self.protocol("WM_DELETE_WINDOW", self._cancel)

        wrap = ttk.Frame(self, padding=(26, 24))
        wrap.pack(fill="both", expand=True)

        badge = ImageTk.PhotoImage(shield_icon(T.px(48)))
        self._images.append(badge)
        tk.Label(wrap, image=badge, bg=T.BG).pack()
        ttk.Label(wrap, text=title, style="Head.TLabel").pack(pady=(12, 2))
        ttk.Label(wrap, text=subtitle, style="Muted.TLabel",
                  wraplength=T.px(300), justify="center").pack()

        self.var = tk.StringVar()
        self.entry = ttk.Entry(wrap, textvariable=self.var, show="●",
                               justify="center", font=T.F_PIN, width=14)
        self.entry.pack(pady=(18, 4), ipady=4)
        self.entry.bind("<Return>", lambda _e: self._submit())
        self.entry.bind("<Escape>", lambda _e: self._cancel())

        self.message = ttk.Label(wrap, text="", style="Danger.TLabel")
        self.message.pack()

        row = ttk.Frame(wrap)
        row.pack(fill="x", pady=(14, 0))
        ttk.Button(row, text="Cancel", command=self._cancel).pack(side="left")
        ttk.Button(row, text="Confirm", style="Accent.TButton",
                   command=self._submit).pack(side="right")

        if allow_recovery:
            ttk.Button(wrap, text="Use recovery key", style="Link.TButton",
                       command=self._recover).pack(pady=(8, 0))

        T.own(self, master)
        self.after(60, self.keep_focus)
        self.after(120, self.entry.focus_set)
        self.grab_set()

    def _submit(self) -> None:
        if cooldown_remaining() > 0:
            self.message.configure(text=f"Locked out for {cooldown_remaining()}s.")
            return
        if self.config_store.check_pin(self.var.get()):
            self.result = True
            self.destroy()
            return
        self.var.set("")
        self.shake()
        self._attempts += 1
        self._alerted = _raise_alert(self.config_store, "AppLock settings",
                                     self._attempts, self._alerted)
        self.message.configure(text="Incorrect PIN.")

    def _recover(self) -> None:
        if recover_with_key(self, self.config_store):
            self.result = True
            self.destroy()

    def _cancel(self) -> None:
        self.result = False
        self.destroy()


def ask_pin(master: tk.Misc, config: Config, title: str = "Confirm your PIN",
            subtitle: str = "Enter your AppLock PIN to continue.",
            allow_recovery: bool = True) -> bool:
    """Modal PIN check. Returns True only on success."""
    if not config.is_configured:
        return True
    dialog = _ModalPin(master, config, title, subtitle, allow_recovery)
    master.wait_window(dialog)
    return dialog.result


class _RecoveryDialog(_PinWindowBase):
    def __init__(self, master: tk.Misc, config: Config) -> None:
        super().__init__(master, "Recovery key", 400, 300)
        self.config_store = config
        self.result = False
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        wrap = ttk.Frame(self, padding=(26, 24))
        wrap.pack(fill="both", expand=True)
        ttk.Label(wrap, text="Enter your recovery key", style="Head.TLabel").pack()
        ttk.Label(
            wrap,
            text="The 20-character key shown when you set up AppLock. "
                 "Using it lets you set a new PIN.",
            style="Muted.TLabel", wraplength=T.px(340), justify="center",
        ).pack(pady=(6, 16))

        self.var = tk.StringVar()
        entry = ttk.Entry(wrap, textvariable=self.var, justify="center",
                          font=("Consolas", 13))
        entry.pack(fill="x", ipady=4)
        entry.bind("<Return>", lambda _e: self._submit())

        self.message = ttk.Label(wrap, text="", style="Danger.TLabel")
        self.message.pack(pady=(8, 0))

        row = ttk.Frame(wrap)
        row.pack(fill="x", pady=(16, 0))
        ttk.Button(row, text="Cancel", command=self.destroy).pack(side="left")
        ttk.Button(row, text="Verify", style="Accent.TButton",
                   command=self._submit).pack(side="right")

        T.own(self, master)
        self.after(60, self.keep_focus)
        self.after(120, entry.focus_set)
        self.grab_set()

    def _submit(self) -> None:
        if not self.config_store.check_recovery_key(self.var.get()):
            self.shake()
            self.message.configure(text="That key is not valid.")
            return
        self.config_store.log("Recovery key used")
        self.result = True
        self.destroy()


def recover_with_key(master: tk.Misc, config: Config) -> bool:
    """Verify the recovery key, then force a new PIN. True if it all went through."""
    dialog = _RecoveryDialog(master, config)
    master.wait_window(dialog)
    if not dialog.result:
        return False
    global _lockout_until
    _lockout_until = 0.0
    return set_new_pin(master, config, first_run=False,
                       reason="Recovery key accepted. Choose a new PIN.")


class _SetPinDialog(_PinWindowBase):
    def __init__(self, master: tk.Misc, config: Config, first_run: bool,
                 reason: str) -> None:
        super().__init__(master, "Set your PIN", 400, 430)
        self.config_store = config
        self.first_run = first_run
        self.result = False
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        wrap = ttk.Frame(self, padding=(28, 24))
        wrap.pack(fill="both", expand=True)

        badge = ImageTk.PhotoImage(shield_icon(T.px(52)))
        self._images.append(badge)
        tk.Label(wrap, image=badge, bg=T.BG).pack()
        ttk.Label(wrap, text="Welcome to AppLock" if first_run else "New PIN",
                  style="Title.TLabel").pack(pady=(12, 4))
        ttk.Label(wrap, text=reason, style="Muted.TLabel",
                  wraplength=T.px(330), justify="center").pack()

        self.pin_var = tk.StringVar()
        self.confirm_var = tk.StringVar()

        ttk.Label(wrap, text="PIN (at least 4 characters)",
                  style="Muted.TLabel").pack(anchor="w", pady=(18, 4))
        first = ttk.Entry(wrap, textvariable=self.pin_var, show="●",
                          font=T.F_PIN, justify="center")
        first.pack(fill="x", ipady=4)

        ttk.Label(wrap, text="Confirm PIN", style="Muted.TLabel").pack(
            anchor="w", pady=(12, 4))
        second = ttk.Entry(wrap, textvariable=self.confirm_var, show="●",
                           font=T.F_PIN, justify="center")
        second.pack(fill="x", ipady=4)
        second.bind("<Return>", lambda _e: self._submit())

        self.message = ttk.Label(wrap, text="", style="Danger.TLabel")
        self.message.pack(pady=(8, 0))

        row = ttk.Frame(wrap)
        row.pack(fill="x", pady=(14, 0))
        if not first_run:
            ttk.Button(row, text="Cancel", command=self.destroy).pack(side="left")
        ttk.Button(row, text="Save PIN", style="Accent.TButton",
                   command=self._submit).pack(side="right")

        T.own(self, master)
        self.after(60, self.keep_focus)
        self.after(120, first.focus_set)
        self.grab_set()

    def _submit(self) -> None:
        pin, confirm = self.pin_var.get(), self.confirm_var.get()
        if len(pin) < 4:
            self.message.configure(text="Use at least 4 characters.")
            self.shake()
            return
        if pin != confirm:
            self.message.configure(text="The two entries do not match.")
            self.confirm_var.set("")
            self.shake()
            return
        self.config_store.set_pin(pin)
        self.config_store.log("PIN set")
        self.result = True
        self.destroy()


class _ShowRecoveryDialog(_PinWindowBase):
    def __init__(self, master: tk.Misc, key: str) -> None:
        super().__init__(master, "Your recovery key", 440, 330)
        self.protocol("WM_DELETE_WINDOW", lambda: None)

        wrap = ttk.Frame(self, padding=(28, 24))
        wrap.pack(fill="both", expand=True)
        ttk.Label(wrap, text="Save your recovery key", style="Head.TLabel").pack()
        ttk.Label(
            wrap,
            text="This is the only way back in if you forget your PIN. "
                 "It is shown once and stored only as a hash.",
            style="Muted.TLabel", wraplength=T.px(370), justify="center",
        ).pack(pady=(6, 16))

        box = tk.Text(wrap, height=1, font=("Consolas", 15), bg=T.SURFACE_ALT,
                      fg=T.SUCCESS, relief="flat", bd=0, highlightthickness=1,
                      highlightbackground=T.BORDER, padx=T.px(10), pady=T.px(10))
        box.insert("1.0", key)
        box.configure(state="disabled")
        box.pack(fill="x")

        self.copied = ttk.Label(wrap, text="", style="Success.TLabel")
        self.copied.pack(pady=(8, 0))

        def copy() -> None:
            self.clipboard_clear()
            self.clipboard_append(key)
            self.copied.configure(text="Copied to clipboard.")

        self.ack = tk.BooleanVar(value=False)
        ack_row = ttk.Frame(wrap)
        ack_row.pack(pady=(14, 0))
        toggle = T.Toggle(ack_row, self.ack, self._sync)
        toggle.pack(side="left")
        ack_label = ttk.Label(ack_row, text="I have written this key down somewhere safe",
                              cursor="hand2")
        ack_label.pack(side="left", padx=(12, 0))
        ack_label.bind("<Button-1>", toggle._click)

        row = ttk.Frame(wrap)
        row.pack(fill="x", pady=(14, 0))
        ttk.Button(row, text="Copy key", command=copy).pack(side="left")
        self.done_btn = ttk.Button(row, text="Done", style="Accent.TButton",
                                   command=self.destroy)
        self.done_btn.pack(side="right")
        self.done_btn.state(["disabled"])

        T.own(self, master)
        self.after(60, self.keep_focus)
        self.grab_set()

    def _sync(self) -> None:
        self.done_btn.state(["!disabled"] if self.ack.get() else ["disabled"])


def show_recovery_key(master: tk.Misc, key: str) -> None:
    """Display a freshly issued recovery key until the user acknowledges it."""
    dialog = _ShowRecoveryDialog(master, key)
    master.wait_window(dialog)


def set_new_pin(master: tk.Misc, config: Config, first_run: bool = False,
                reason: str = "") -> bool:
    """Run the set-PIN flow; on first run also issue a recovery key."""
    if not reason:
        reason = ("Pick a PIN. You will enter it whenever a locked app opens."
                  if first_run else "Enter a new PIN for AppLock.")
    dialog = _SetPinDialog(master, config, first_run, reason)
    master.wait_window(dialog)
    if not dialog.result:
        return False
    show_recovery_key(master, config.reset_recovery_key())
    return True
