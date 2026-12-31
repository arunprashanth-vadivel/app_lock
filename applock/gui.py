"""The manager window: choose what is locked and how AppLock behaves."""

from __future__ import annotations

import os
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Dict, List, Optional

from PIL import ImageTk

from . import autostart
from . import camera, intruder
from . import theme as T
from .config import BLOCKED_EXES, CONFIG_DIR, Config
from .monitor import ProcessMonitor
from .prompt import ask_pin, set_new_pin, show_recovery_key
from .winicon import app_image, shield_icon


class AppPicker(tk.Toplevel):
    """Pick an app to lock: from what is running, or by browsing for an .exe."""

    def __init__(self, master: tk.Misc, monitor: ProcessMonitor) -> None:
        super().__init__(master)
        self.monitor = monitor
        self.selection: Optional[Dict[str, str]] = None
        self._images: List[ImageTk.PhotoImage] = []
        self._rows: Dict[str, Dict[str, str]] = {}
        self._all: List[Dict[str, str]] = []

        self.title("Add an app to lock")
        self.configure(bg=T.BG)
        T.centre(self, 520, 560)
        T.own(self, master)

        wrap = ttk.Frame(self, padding=(20, 18))
        wrap.pack(fill="both", expand=True)

        ttk.Label(wrap, text="Choose an app", style="Head.TLabel").pack(anchor="w")
        ttk.Label(wrap, text="Pick from what is running now, or browse to any .exe.",
                  style="Muted.TLabel").pack(anchor="w", pady=(2, 12))

        self.search_var = tk.StringVar()
        search = ttk.Entry(wrap, textvariable=self.search_var)
        search.pack(fill="x")
        self.search_var.trace_add("write", lambda *_: self._filter())

        opts = ttk.Frame(wrap)
        opts.pack(fill="x", pady=(10, 0))
        self.show_all = tk.BooleanVar(value=False)
        toggle = T.Toggle(opts, self.show_all, self._load)
        toggle.pack(side="left")
        label = ttk.Label(opts, text="Include background processes",
                          style="Muted.TLabel", cursor="hand2")
        label.pack(side="left", padx=(10, 0))
        label.bind("<Button-1>", toggle._click)

        holder = ttk.Frame(wrap)
        holder.pack(fill="both", expand=True, pady=(12, 12))
        self.tree = ttk.Treeview(holder, columns=("exe",), show="tree headings",
                                 selectmode="browse")
        self.tree.heading("#0", text="Application", anchor="w")
        self.tree.heading("exe", text="Executable", anchor="w")
        self.tree.column("#0", width=T.px(250), stretch=True)
        self.tree.column("exe", width=T.px(200), stretch=True)
        scroll = ttk.Scrollbar(holder, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda _e: self._confirm())

        row = ttk.Frame(wrap)
        row.pack(fill="x")
        ttk.Button(row, text="Browse for .exe\u2026", command=self._browse).pack(side="left")
        ttk.Button(row, text="Cancel", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(row, text="Lock this app", style="Accent.TButton",
                   command=self._confirm).pack(side="right")

        T.dark_titlebar(self)
        self.after(60, search.focus_set)
        self.after(60, self._ensure_visible)
        self.grab_set()
        self._load()

    def _ensure_visible(self) -> None:
        """A grab-holding window that is not mapped freezes the whole app."""
        try:
            if self.state() != "normal":
                self.deiconify()
            self.lift()
        except tk.TclError:
            pass

    def _load(self) -> None:
        self._all = [
            app for app in self.monitor.running_apps(
                windowed_only=not self.show_all.get())
            if app["exe"].lower() not in BLOCKED_EXES
        ]
        self._filter()

    def _filter(self) -> None:
        needle = self.search_var.get().strip().lower()
        self.tree.delete(*self.tree.get_children())
        self._rows.clear()
        for app in self._all:
            haystack = f"{app['name']} {app['exe']}".lower()
            if needle and needle not in haystack:
                continue
            icon = ImageTk.PhotoImage(app_image(app["path"], app["name"], T.px(22)))
            self._images.append(icon)
            iid = self.tree.insert("", "end", text=f"  {app['name']}",
                                   image=icon, values=(app["exe"],))
            self._rows[iid] = app

    def _browse(self) -> None:
        path = filedialog.askopenfilename(
            parent=self, title="Select an application",
            initialdir=os.environ.get("ProgramFiles", "C:\\"),
            filetypes=[("Applications", "*.exe"), ("All files", "*.*")],
        )
        if not path:
            return
        exe = os.path.basename(path)
        self.selection = {
            "exe": exe,
            "path": path,
            "name": os.path.splitext(exe)[0].replace("_", " ").title(),
        }
        self.destroy()

    def _confirm(self) -> None:
        iid = self.tree.focus() or (self.tree.selection() or [None])[0]
        if not iid or iid not in self._rows:
            messagebox.showinfo("Pick an app",
                                "Select an app from the list first.", parent=self)
            return
        self.selection = self._rows[iid]
        self.destroy()


class ManagerWindow(tk.Toplevel):
    """Main UI. Opened from the tray; hidden rather than destroyed on close."""

    def __init__(self, master: tk.Misc, config: Config, monitor: ProcessMonitor,
                 controller) -> None:
        super().__init__(master)
        self.config_store = config
        self.monitor = monitor
        self.controller = controller
        self._images: List[ImageTk.PhotoImage] = []
        self._row_images: List[ImageTk.PhotoImage] = []
        self._refresh_job: Optional[str] = None

        self.title("AppLock")
        self.configure(bg=T.BG)
        self.minsize(T.px(720), T.px(560))
        T.centre(self, 820, 640)
        icon = ImageTk.PhotoImage(shield_icon(64))
        self._images.append(icon)
        try:
            self.iconphoto(False, icon)
        except tk.TclError:
            pass
        self.protocol("WM_DELETE_WINDOW", self.hide)

        self._build_header()
        self._build_tabs()
        T.dark_titlebar(self)
        self._tick()

    # --------------------------------------------------------------- header

    def _build_header(self) -> None:
        header = ttk.Frame(self, padding=(22, 18, 22, 14))
        header.pack(fill="x")

        badge = ImageTk.PhotoImage(shield_icon(T.px(40)))
        self._images.append(badge)
        tk.Label(header, image=badge, bg=T.BG).pack(side="left", padx=(0, 12))

        titles = ttk.Frame(header)
        titles.pack(side="left")
        ttk.Label(titles, text="AppLock", style="Title.TLabel").pack(anchor="w")
        self.status_label = ttk.Label(titles, text="", style="Success.TLabel")
        self.status_label.pack(anchor="w")

        self.pause_btn = ttk.Button(header, text="Pause protection",
                                    command=self._toggle_pause)
        self.pause_btn.pack(side="right")
        self.stats_label = ttk.Label(header, text="", style="Muted.TLabel")
        self.stats_label.pack(side="right", padx=(0, 16))

        T.separator(self)

    # ----------------------------------------------------------------- tabs

    def _build_tabs(self) -> None:
        notebook = ttk.Notebook(self, padding=(16, 10, 16, 16))
        notebook.pack(fill="both", expand=True)
        notebook.add(self._apps_tab(notebook), text="Protected apps")
        notebook.add(self._settings_tab(notebook), text="Settings")
        notebook.add(self._security_tab(notebook), text="Security")

    def _apps_tab(self, parent: tk.Misc) -> ttk.Frame:
        tab = ttk.Frame(parent, padding=(6, 14))

        bar = ttk.Frame(tab)
        bar.pack(fill="x", pady=(0, 12))
        ttk.Button(bar, text="+  Add app", style="Accent.TButton",
                   command=self._add_app).pack(side="left")
        ttk.Button(bar, text="Lock now", command=self._lock_now).pack(side="left", padx=(8, 0))
        ttk.Button(bar, text="Disable", command=self._toggle_enabled).pack(side="left", padx=(8, 0))
        ttk.Button(bar, text="Remove", style="Danger.TButton",
                   command=self._remove_app).pack(side="left", padx=(8, 0))

        holder = ttk.Frame(tab)
        holder.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(holder, columns=("exe", "status"),
                                 show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="Application", anchor="w")
        self.tree.heading("exe", text="Executable", anchor="w")
        self.tree.heading("status", text="State", anchor="w")
        self.tree.column("#0", width=T.px(280), stretch=True)
        self.tree.column("exe", width=T.px(210), stretch=False)
        self.tree.column("status", width=T.px(150), stretch=False, anchor="w")
        scroll = ttk.Scrollbar(holder, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.tag_configure("disabled", foreground=T.MUTED)
        self.tree.tag_configure("unlocked", foreground=T.SUCCESS)

        self.empty_label = ttk.Label(
            tab,
            text="No apps are locked yet. Use \u201cAdd app\u201d to protect one.",
            style="Muted.TLabel",
        )
        self._refresh_apps()
        return tab

    def _settings_tab(self, parent: tk.Misc) -> ttk.Frame:
        scroller = T.ScrollFrame(parent)
        tab = ttk.Frame(scroller.body, padding=(18, 18, 24, 18))
        tab.pack(fill="both", expand=True)
        self._setting_vars: Dict[str, tk.Variable] = {}

        def spin(label: str, key: str, lo: float, hi: float, step: float,
                 hint: str) -> None:
            block = ttk.Frame(tab)
            block.pack(fill="x", pady=(0, 14))
            ttk.Label(block, text=label, style="Head.TLabel").pack(anchor="w")
            ttk.Label(block, text=hint, style="Muted.TLabel").pack(anchor="w", pady=(1, 6))
            var = tk.StringVar(value=str(self.config_store.get(key)))
            self._setting_vars[key] = var
            box = ttk.Spinbox(block, from_=lo, to=hi, increment=step,
                              textvariable=var, width=10,
                              command=lambda k=key: self._save_number(k))
            box.pack(anchor="w")
            box.bind("<FocusOut>", lambda _e, k=key: self._save_number(k))
            box.bind("<Return>", lambda _e, k=key: self._save_number(k))

        def check(label: str, key: str, hint: str, on_change=None) -> None:
            block = ttk.Frame(tab)
            block.pack(fill="x", pady=(0, 14))
            var = tk.BooleanVar(value=bool(self.config_store.get(key)))
            self._setting_vars[key] = var

            def handler(k=key, v=var, cb=on_change) -> None:
                self.config_store.set(k, bool(v.get()))
                if cb:
                    cb(bool(v.get()))

            row = ttk.Frame(block)
            row.pack(fill="x")
            toggle = T.Toggle(row, var, handler)
            toggle.pack(side="left")
            text = ttk.Label(row, text=label, style="TLabel", cursor="hand2")
            text.pack(side="left", padx=(12, 0))
            text.bind("<Button-1>", toggle._click)
            ttk.Label(block, text=hint, style="Muted.TLabel").pack(
                anchor="w", padx=(T.px(52), 0), pady=(2, 0))

        spin("Stay unlocked for", "grace_period", 10, 86400, 30,
             "Seconds an app keeps running after a correct PIN, before it is "
             "challenged again.")
        spin("Wrong attempts allowed", "max_attempts", 1, 10, 1,
             "After this many wrong PINs the app is closed and a cooldown starts.")
        spin("Cooldown after failures (seconds)", "lockout_seconds", 5, 3600, 15,
             "How long every unlock is refused once the attempt limit is hit.")
        spin("Scan interval (seconds)", "scan_interval", 0.1, 3.0, 0.05,
             "Lower catches apps faster; higher uses less CPU. 0.25 is a good "
             "balance.")

        T.separator(tab, pady=(4, 14))

        check("Re-lock as soon as the app closes", "relock_on_close",
              "Otherwise the unlock lasts the full grace period.")
        check("Challenge apps that were already open at startup",
              "lock_already_running",
              "Prevents leaving an app open to sidestep the lock.")
        check("Ask again when you switch back to a locked app", "lock_on_focus",
              "Without this, unlocking an app once and minimising it instead "
              "of closing it lets you return to it with no PIN.")
        check("Keep an activity log", "log_activity",
              f"Written to {CONFIG_DIR / 'activity.log'}.")
        check("Start AppLock with Windows", "autostart",
              "Adds a per-user startup entry. No admin rights needed.",
              on_change=self._apply_autostart)

        T.separator(tab, pady=(4, 14))
        self._build_alerts(tab, spin, check)
        return scroller

    # ---------------------------------------------------------------- alerts

    def _build_alerts(self, tab: tk.Misc, spin, check) -> None:
        """Photograph whoever fails the PIN, and email the picture."""
        ttk.Label(tab, text="Intruder alerts", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            tab,
            text="When someone gets your PIN wrong, AppLock can take a photo "
                 "with the webcam and email it to you.",
            style="Muted.TLabel", wraplength=T.px(620), justify="left",
        ).pack(anchor="w", pady=(2, 14))

        check("Photograph failed PIN attempts", "alerts_enabled",
              "Needs a webcam and the Gmail details below.")
        spin("Take the photo after this many wrong attempts",
             "alert_after_attempts", 1, 10, 1,
             "1 means the very first wrong PIN triggers it.")

        self._mail_vars: Dict[str, tk.StringVar] = {}

        def field(label: str, key: str, hint: str, secret: bool = False):
            block = ttk.Frame(tab)
            block.pack(fill="x", pady=(0, 12))
            ttk.Label(block, text=label, style="Head.TLabel").pack(anchor="w")
            ttk.Label(block, text=hint, style="Muted.TLabel",
                      wraplength=T.px(600), justify="left").pack(anchor="w",
                                                                 pady=(1, 6))
            var = tk.StringVar(value="" if secret
                               else str(self.config_store.get(key, "")))
            self._mail_vars[key] = var
            entry = ttk.Entry(block, textvariable=var, width=46,
                              show="\u25cf" if secret else "")
            entry.pack(anchor="w")
            if not secret:
                entry.bind("<FocusOut>", lambda _e, k=key: self._save_mail_field(k))
                entry.bind("<Return>", lambda _e, k=key: self._save_mail_field(k))
            return entry

        field("Gmail address", "alert_email_from",
              "The account the alert is sent from.")

        self._pw_entry = field(
            "Gmail app password", "mail_password",
            "Not your normal Google password. Create a 16-character App "
            "Password at Google Account > Security > 2-Step Verification > "
            "App passwords. It is stored encrypted for your Windows account.",
            secret=True,
        )
        pw_row = ttk.Frame(tab)
        pw_row.pack(fill="x", pady=(0, 12))
        ttk.Button(pw_row, text="Save password",
                   command=self._save_mail_password).pack(side="left")
        self._pw_state = ttk.Label(pw_row, text="", style="Muted.TLabel")
        self._pw_state.pack(side="left", padx=(12, 0))
        self._refresh_pw_state()

        field("Send alerts to", "alert_email_to",
              "Leave blank to send them to the Gmail address above.")

        check("Also keep a copy on this PC", "alert_keep_local",
              f"Saved in {CONFIG_DIR / 'intruders'}.")

        cams = camera.list_cameras()
        ttk.Label(tab,
                  text=("Camera: " + (", ".join(cams) if cams
                                      else "none detected")),
                  style="Muted.TLabel").pack(anchor="w", pady=(0, 10))

        buttons = ttk.Frame(tab)
        buttons.pack(fill="x", pady=(0, 6))
        self._test_photo_btn = ttk.Button(buttons, text="Test camera",
                                          command=self._test_camera)
        self._test_photo_btn.pack(side="left")
        self._test_mail_btn = ttk.Button(buttons, text="Send test email",
                                         style="Accent.TButton",
                                         command=self._test_email)
        self._test_mail_btn.pack(side="left", padx=(8, 0))
        ttk.Button(buttons, text="Open photo folder",
                   command=self._open_photos).pack(side="left", padx=(8, 0))

        self._alert_status = ttk.Label(tab, text="", style="Muted.TLabel",
                                       wraplength=T.px(620), justify="left")
        self._alert_status.pack(anchor="w", pady=(8, 0))

    def _refresh_pw_state(self) -> None:
        saved = self.config_store.has_mail_password()
        self._pw_state.configure(
            text="A password is saved." if saved else "No password saved yet.",
            style="Success.TLabel" if saved else "Muted.TLabel",
        )

    def _save_mail_field(self, key: str) -> None:
        var = self._mail_vars.get(key)
        if var is not None:
            self.config_store.set(key, var.get().strip())

    def _save_mail_password(self) -> None:
        var = self._mail_vars.get("mail_password")
        if var is None:
            return
        raw = var.get()
        if not raw.strip():
            self._alert(False, "Type the app password first.")
            return
        if self.config_store.set_mail_password(raw):
            var.set("")
            self._refresh_pw_state()
            self._alert(True, "App password saved and encrypted.")
        else:
            self._alert(False, "Windows would not encrypt the password.")

    def _alert(self, ok: bool, message: str) -> None:
        if not self.winfo_exists():
            return
        self._alert_status.configure(
            text=message, style="Success.TLabel" if ok else "Danger.TLabel")

    def _busy(self, busy: bool) -> None:
        for btn in (self._test_photo_btn, self._test_mail_btn):
            btn.state(["disabled"] if busy else ["!disabled"])

    def _await(self, holder: Dict, finish, tries: int = 0) -> None:
        """Poll a background result from the Tk thread.

        Tkinter is not thread-safe: calling self.after() from the worker is
        what made "Test camera" take the photo and then never update the
        screen. The worker only drops its result in a dict; every Tk call
        stays here on the main thread.
        """
        if not self.winfo_exists():
            return
        if "value" in holder:
            self._busy(False)
            finish(holder["value"])
            return
        if tries > 600:                       # ~60 seconds
            self._busy(False)
            self._alert(False, "Timed out waiting for the camera or the mail "
                               "server.")
            return
        self.after(100, self._await, holder, finish, tries + 1)

    def _test_camera(self) -> None:
        self._busy(True)
        self._alert(True, "Taking a photo\u2026")
        holder: Dict = {}

        def work() -> None:
            try:
                holder["value"] = intruder.capture_now(self.config_store, "test")
            except Exception as exc:          # never leave the poller hanging
                holder["value"] = (None, f"{type(exc).__name__}: {exc}")

        def finish(value) -> None:
            shot, detail = value
            if shot is None:
                self._alert(False, f"No photo: {detail}")
            else:
                self._alert(True, f"Photo saved ({detail}): {shot}")

        threading.Thread(target=work, daemon=True).start()
        self._await(holder, finish)

    def _test_email(self) -> None:
        for key in ("alert_email_from", "alert_email_to"):
            self._save_mail_field(key)
        if not (self.config_store.get("alert_email_from") or "").strip():
            self._alert(False, "Enter your Gmail address first.")
            return
        if not self.config_store.has_mail_password():
            self._alert(False, "Save an app password first.")
            return

        self._busy(True)
        self._alert(True, "Taking a photo and sending\u2026")
        holder: Dict = {}

        def done(ok: bool, message: str) -> None:
            holder["value"] = (ok, message)

        def finish(value) -> None:
            ok, message = value
            self._alert(ok, message)

        intruder.send_test(self.config_store, with_photo=True, on_done=done)
        self._await(holder, finish)

    def _open_photos(self) -> None:
        folder = intruder.photo_dir(self.config_store)
        try:
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(folder)
        except OSError as exc:
            self._alert(False, f"Could not open {folder}: {exc}")

    def _security_tab(self, parent: tk.Misc) -> ttk.Frame:
        tab = ttk.Frame(parent, padding=(18, 18))

        row = ttk.Frame(tab)
        row.pack(fill="x", pady=(0, 6))
        ttk.Label(row, text="Credentials", style="Head.TLabel").pack(anchor="w")
        ttk.Label(tab, text="Your PIN is stored only as a salted PBKDF2 hash.",
                  style="Muted.TLabel").pack(anchor="w", pady=(0, 10))

        buttons = ttk.Frame(tab)
        buttons.pack(fill="x", pady=(0, 16))
        ttk.Button(buttons, text="Change PIN", style="Accent.TButton",
                   command=self._change_pin).pack(side="left")
        ttk.Button(buttons, text="New recovery key",
                   command=self._new_recovery).pack(side="left", padx=(8, 0))

        T.separator(tab, pady=(0, 14))

        head = ttk.Frame(tab)
        head.pack(fill="x")
        ttk.Label(head, text="Activity", style="Head.TLabel").pack(side="left")
        ttk.Button(head, text="Refresh", style="Link.TButton",
                   command=self._refresh_log).pack(side="right")
        ttk.Button(head, text="Clear", style="Link.TButton",
                   command=self._clear_log).pack(side="right", padx=(0, 10))

        holder = ttk.Frame(tab)
        holder.pack(fill="both", expand=True, pady=(8, 0))
        self.log_box = tk.Text(holder, bg=T.SURFACE, fg=T.MUTED, relief="flat",
                               bd=0, highlightthickness=1, font=("Consolas", 9),
                               highlightbackground=T.BORDER, padx=T.px(10), pady=T.px(8),
                               wrap="none")
        scroll = ttk.Scrollbar(holder, orient="vertical", command=self.log_box.yview)
        self.log_box.configure(yscrollcommand=scroll.set, state="disabled")
        self.log_box.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self._refresh_log()
        return tab

    # -------------------------------------------------------------- actions

    def _selected_exe(self) -> Optional[str]:
        iid = self.tree.focus() or (self.tree.selection() or [None])[0]
        return iid or None

    def _add_app(self) -> None:
        picker = AppPicker(self, self.monitor)
        self.wait_window(picker)
        choice = picker.selection
        if not choice:
            return
        try:
            added = self.config_store.add_app(choice["exe"], choice["name"],
                                              choice.get("path", ""))
        except ValueError as exc:
            messagebox.showwarning("Cannot lock this", str(exc), parent=self)
            return
        if not added:
            messagebox.showinfo("Already locked",
                                f"{choice['name']} is already protected.", parent=self)
            return
        self.config_store.log(f"Added {choice['name']} to the protected list")
        self._refresh_apps()

        if self.monitor.is_running(choice["exe"]):
            if messagebox.askyesno(
                "Close it now?",
                f"{choice['name']} is running right now.\n\n"
                "Close it so the lock takes effect immediately?",
                parent=self,
            ):
                self.monitor.close_running(choice["exe"])

    def _remove_app(self) -> None:
        exe = self._selected_exe()
        if not exe:
            return
        if not ask_pin(self, self.config_store, "Confirm removal",
                       "Enter your PIN to stop protecting this app."):
            return
        self.config_store.remove_app(exe)
        self.config_store.log(f"Removed {exe} from the protected list")
        self._refresh_apps()

    def _toggle_enabled(self) -> None:
        exe = self._selected_exe()
        if not exe:
            return
        entry = next((a for a in self.config_store.apps()
                      if a["exe"].lower() == exe.lower()), None)
        if not entry:
            return
        enabling = not entry.get("enabled", True)
        if not enabling and not ask_pin(self, self.config_store, "Confirm",
                                        "Enter your PIN to disable this lock."):
            return
        self.config_store.set_app_enabled(exe, enabling)
        self._refresh_apps()

    def _lock_now(self) -> None:
        """Re-arm the lock and put the app out of sight straight away."""
        exe = self._selected_exe()
        targets = [exe] if exe else [a["exe"] for a in self.config_store.apps()]
        for name in targets:
            self.config_store.revoke(name)
            self.monitor.hide_windows(name)
        self._refresh_apps()

    def _toggle_pause(self) -> None:
        if self.monitor.paused:
            self.monitor.unpause()
            self.config_store.log("Protection resumed")
        else:
            if not ask_pin(self, self.config_store, "Pause protection",
                           "Enter your PIN to stop locking apps."):
                return
            self.monitor.pause()
            self.config_store.log("Protection paused")
        self.controller.refresh_tray()
        self._tick(reschedule=False)

    def _change_pin(self) -> None:
        if not ask_pin(self, self.config_store, "Current PIN",
                       "Enter your current PIN first."):
            return
        if set_new_pin(self, self.config_store, first_run=False):
            messagebox.showinfo("PIN updated",
                                "Your PIN and recovery key have been replaced.",
                                parent=self)

    def _new_recovery(self) -> None:
        if not ask_pin(self, self.config_store, "Confirm your PIN",
                       "Enter your PIN to issue a new recovery key.",
                       allow_recovery=False):
            return
        key = self.config_store.reset_recovery_key()
        self.config_store.log("Recovery key regenerated")
        show_recovery_key(self, key)

    def _apply_autostart(self, enabled: bool) -> None:
        if not autostart.apply(enabled):
            messagebox.showwarning(
                "Startup entry",
                "Windows would not let AppLock change the startup entry.",
                parent=self,
            )

    def _save_number(self, key: str) -> None:
        var = self._setting_vars.get(key)
        if var is None:
            return
        raw = str(var.get()).strip()
        try:
            value = float(raw)
        except ValueError:
            var.set(str(self.config_store.get(key)))
            return
        if key in {"grace_period", "max_attempts", "lockout_seconds"}:
            value = int(value)
        self.config_store.set(key, value)
        var.set(str(value))

    def _refresh_log(self) -> None:
        lines = self.config_store.read_log(300)
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.insert("1.0", "\n".join(reversed(lines)) or "Nothing logged yet.")
        self.log_box.configure(state="disabled")

    def _clear_log(self) -> None:
        if messagebox.askyesno("Clear log", "Delete the activity log?", parent=self):
            self.config_store.clear_log()
            self._refresh_log()

    # -------------------------------------------------------------- refresh

    def _refresh_apps(self) -> None:
        selected = self._selected_exe()
        self.tree.delete(*self.tree.get_children())
        self._row_images.clear()
        apps = self.config_store.apps()

        for entry in apps:
            exe = entry["exe"]
            icon = ImageTk.PhotoImage(app_image(entry.get("path", ""), entry["name"], T.px(22)))
            self._row_images.append(icon)
            state, tag = self._state_for(entry)
            self.tree.insert("", "end", iid=exe, text=f"  {entry['name']}",
                             image=icon, values=(exe, state),
                             tags=(tag,) if tag else ())

        if apps:
            self.empty_label.pack_forget()
        else:
            self.empty_label.pack(pady=20)
        if selected and self.tree.exists(selected):
            self.tree.selection_set(selected)
            self.tree.focus(selected)

    def _state_for(self, entry: Dict) -> tuple:
        exe = entry["exe"]
        if not entry.get("enabled", True):
            return "Disabled", "disabled"
        expiry = self.config_store.grant_expiry(exe)
        if expiry and expiry > time.time():
            left = int(expiry - time.time())
            return f"Unlocked \u2013 {left // 60}:{left % 60:02d}", "unlocked"
        return "Locked", ""

    def _update_states(self) -> None:
        for entry in self.config_store.apps():
            exe = entry["exe"]
            if not self.tree.exists(exe):
                self._refresh_apps()
                return
            state, tag = self._state_for(entry)
            if self.tree.set(exe, "status") != state:
                self.tree.set(exe, "status", state)
                self.tree.item(exe, tags=(tag,) if tag else ())

    def _tick(self, reschedule: bool = True) -> None:
        if not self.winfo_exists():
            return
        paused = self.monitor.paused
        self.status_label.configure(
            text="Protection paused" if paused else "Protection active",
            style="Danger.TLabel" if paused else "Success.TLabel",
        )
        self.pause_btn.configure(
            text="Resume protection" if paused else "Pause protection")
        self.stats_label.configure(
            text=f"{len(self.config_store.apps())} protected   \u00b7   "
                 f"{self.monitor.blocked_count} blocked   \u00b7   "
                 f"{self.monitor.unlock_count} unlocked"
        )
        try:
            self._update_states()
        except tk.TclError:
            pass
        if reschedule:
            self._refresh_job = self.after(1000, self._tick)

    # ------------------------------------------------------------ visibility

    def show(self) -> None:
        self.deiconify()
        self.lift()
        self.focus_force()
        self._refresh_apps()
        self._refresh_log()

    def hide(self) -> None:
        self.withdraw()
