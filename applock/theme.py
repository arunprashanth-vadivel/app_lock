"""Shared dark theme and small Tk helpers."""

from __future__ import annotations

import ctypes
import tkinter as tk
from tkinter import ttk


def _init_dpi() -> float:
    """Opt into DPI awareness before any window exists, and report the scale.

    Without this Windows bitmap-stretches the whole app on a scaled display,
    which looks soft. Must run before the Tk root is created.
    """
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # system DPI aware
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            return 1.0
    try:
        hdc = ctypes.windll.user32.GetDC(0)
        dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)  # LOGPIXELSX
        ctypes.windll.user32.ReleaseDC(0, hdc)
    except (AttributeError, OSError):
        return 1.0
    return (dpi or 96) / 96.0


SCALE = _init_dpi()

# Windows groups taskbar buttons by AppUserModelID. With none set, a Tk app
# run through pythonw.exe inherits Python's identity -- and Python's icon --
# no matter what icon its windows carry. Claiming an ID of our own makes
# Windows treat AppLock as its own application and use our icon.
APP_ID = "ArunPrashanth.AppLock.Manager.1"


def set_app_id(app_id: str = APP_ID) -> bool:
    """Must run before the first window is created."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        return True
    except (AttributeError, OSError):
        return False


set_app_id()


def px(value: float) -> int:
    """Convert a design-time pixel measurement to physical pixels."""
    return int(round(value * SCALE))

BG = "#14161c"
SURFACE = "#1b1e27"
SURFACE_ALT = "#232734"
HOVER = "#2b3040"
BORDER = "#2e3342"
TEXT = "#e8eaf0"
MUTED = "#98a0b3"
ACCENT = "#5b7cfa"
ACCENT_HOVER = "#7089fb"
ACCENT_DIM = "#3b4a8c"
DANGER = "#e2565f"
DANGER_HOVER = "#ea6b73"
SUCCESS = "#2eb289"
WARN = "#e8a838"

FONT = "Segoe UI"
F_TITLE = (FONT, 18, "bold")
F_HEAD = (FONT, 12, "bold")
F_BODY = (FONT, 10)
F_SMALL = (FONT, 9)
F_TINY = (FONT, 8)
F_PIN = ("Consolas", 20)


def apply_theme(root: tk.Misc) -> ttk.Style:
    try:
        # Tk sizes point-based fonts by this; keeps text crisp at any scaling.
        root.tk.call("tk", "scaling", SCALE * 96.0 / 72.0)
    except tk.TclError:
        pass

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure(".", background=BG, foreground=TEXT, font=F_BODY,
                    borderwidth=0, focuscolor=BG)
    style.configure("TFrame", background=BG)
    style.configure("Card.TFrame", background=SURFACE)
    style.configure("Alt.TFrame", background=SURFACE_ALT)

    style.configure("TLabel", background=BG, foreground=TEXT, font=F_BODY)
    style.configure("Card.TLabel", background=SURFACE, foreground=TEXT)
    style.configure("Title.TLabel", background=BG, foreground=TEXT, font=F_TITLE)
    style.configure("Head.TLabel", background=BG, foreground=TEXT, font=F_HEAD)
    style.configure("Muted.TLabel", background=BG, foreground=MUTED, font=F_SMALL)
    style.configure("CardMuted.TLabel", background=SURFACE, foreground=MUTED, font=F_SMALL)
    style.configure("Danger.TLabel", background=BG, foreground=DANGER, font=F_SMALL)
    style.configure("Success.TLabel", background=BG, foreground=SUCCESS, font=F_SMALL)

    style.configure("TButton", background=SURFACE_ALT, foreground=TEXT,
                    font=F_BODY, padding=(14, 8), relief="flat")
    style.map("TButton",
              background=[("active", HOVER), ("disabled", SURFACE)],
              foreground=[("disabled", MUTED)])

    style.configure("Accent.TButton", background=ACCENT, foreground="#ffffff",
                    font=(FONT, 10, "bold"), padding=(16, 9))
    style.map("Accent.TButton",
              background=[("active", ACCENT_HOVER), ("disabled", ACCENT_DIM)],
              foreground=[("disabled", "#c2c8de")])

    style.configure("Danger.TButton", background=SURFACE_ALT, foreground=DANGER,
                    padding=(14, 8))
    style.map("Danger.TButton",
              background=[("active", DANGER), ("disabled", SURFACE)],
              foreground=[("active", "#ffffff"), ("disabled", MUTED)])

    style.configure("Link.TButton", background=BG, foreground=MUTED,
                    font=F_SMALL, padding=(4, 2))
    style.map("Link.TButton", background=[("active", BG)],
              foreground=[("active", ACCENT)])

    style.configure("TEntry", fieldbackground=SURFACE_ALT, background=SURFACE_ALT,
                    foreground=TEXT, insertcolor=TEXT, bordercolor=BORDER,
                    lightcolor=BORDER, darkcolor=BORDER, padding=8)
    style.map("TEntry", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)])

    style.configure("TCheckbutton", background=BG, foreground=TEXT, font=F_BODY,
                    padding=(0, 4), focusthickness=0,
                    indicatorbackground=SURFACE_ALT, indicatorforeground=TEXT,
                    indicatormargin=(0, 0, px(9), 0), indicatorrelief="flat",
                    bordercolor=BORDER, lightcolor=SURFACE_ALT, darkcolor=SURFACE_ALT,
                    upperbordercolor=BORDER, lowerbordercolor=BORDER)
    style.map("TCheckbutton",
              background=[("active", BG)],
              foreground=[("disabled", MUTED)],
              indicatorbackground=[("selected", ACCENT), ("active", HOVER)],
              indicatorforeground=[("selected", "#ffffff")],
              bordercolor=[("selected", ACCENT), ("active", ACCENT)],
              upperbordercolor=[("selected", ACCENT), ("active", ACCENT)],
              lowerbordercolor=[("selected", ACCENT), ("active", ACCENT)])

    style.configure("TNotebook", background=BG, borderwidth=0, bordercolor=BG,
                    lightcolor=BG, darkcolor=BG, tabmargins=(0, 6, 0, 0))
    style.configure("TNotebook.Tab", background=BG, foreground=MUTED,
                    font=F_BODY, padding=(18, 9), borderwidth=0,
                    bordercolor=BG, lightcolor=BG, darkcolor=BG)
    style.map("TNotebook.Tab",
              background=[("selected", SURFACE)],
              lightcolor=[("selected", SURFACE)],
              bordercolor=[("selected", SURFACE)],
              foreground=[("selected", TEXT), ("active", TEXT)])

    style.configure("Treeview", background=SURFACE, fieldbackground=SURFACE,
                    foreground=TEXT, rowheight=px(40), borderwidth=0, font=F_BODY,
                    bordercolor=SURFACE, lightcolor=SURFACE, darkcolor=SURFACE,
                    relief="flat")
    style.map("Treeview",
              background=[("selected", ACCENT_DIM)],
              foreground=[("selected", TEXT)])
    style.configure("Treeview.Heading", background=SURFACE_ALT, foreground=MUTED,
                    font=F_SMALL, relief="flat", padding=(10, 8),
                    bordercolor=SURFACE_ALT, lightcolor=SURFACE_ALT,
                    darkcolor=SURFACE_ALT)
    style.map("Treeview.Heading", background=[("active", HOVER)])

    # A plain thumb on a flat trough -- clam's default arrow buttons look
    # out of place against the dark surface.
    for orient in ("Vertical", "Horizontal"):
        side = "ns" if orient == "Vertical" else "ew"
        style.layout(f"{orient}.TScrollbar", [
            (f"{orient}.Scrollbar.trough", {
                "sticky": side,
                "children": [(f"{orient}.Scrollbar.thumb",
                              {"expand": "1", "sticky": "nswe"})],
            }),
        ])
    style.configure("TScrollbar", background=SURFACE_ALT, troughcolor=SURFACE,
                    bordercolor=SURFACE, lightcolor=SURFACE_ALT,
                    darkcolor=SURFACE_ALT, arrowcolor=MUTED, width=px(10))
    style.map("TScrollbar", background=[("active", HOVER)])

    style.configure("TSpinbox", fieldbackground=SURFACE_ALT, background=SURFACE_ALT,
                    foreground=TEXT, insertcolor=TEXT, arrowcolor=MUTED,
                    bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER,
                    arrowsize=px(11), padding=6)
    style.map("TSpinbox", bordercolor=[("focus", ACCENT)],
              lightcolor=[("focus", ACCENT)], arrowcolor=[("active", TEXT)])
    style.configure("TCombobox", fieldbackground=SURFACE_ALT, background=SURFACE_ALT,
                    foreground=TEXT, arrowcolor=MUTED, bordercolor=BORDER,
                    lightcolor=BORDER, darkcolor=BORDER, padding=6)

    return style


class Toggle(tk.Canvas):
    """A pill switch. ttk's clam checkbox glyph is too ambiguous to trust."""

    def __init__(self, parent: tk.Misc, variable: tk.BooleanVar,
                 command=None, background: str = BG) -> None:
        self._tw, self._th = px(40), px(22)
        super().__init__(parent, width=self._tw, height=self._th, bg=background,
                         highlightthickness=0, bd=0, cursor="hand2", takefocus=1)
        self.variable = variable
        self.command = command
        self.bind("<Button-1>", self._click)
        self.bind("<space>", self._click)
        self.bind("<Return>", self._click)
        variable.trace_add("write", lambda *_: self.redraw())
        self.redraw()

    def _click(self, _event=None) -> str:
        self.variable.set(not self.variable.get())
        if self.command:
            self.command()
        return "break"

    def redraw(self) -> None:
        self.delete("all")
        on = bool(self.variable.get())
        track = ACCENT if on else SURFACE_ALT
        pad = max(1, px(2))
        r = self._th / 2

        self.create_oval(0, 0, self._th, self._th, fill=track, outline=track)
        self.create_oval(self._tw - self._th, 0, self._tw, self._th,
                         fill=track, outline=track)
        self.create_rectangle(r, 0, self._tw - r, self._th, fill=track, outline=track)
        if not on:
            self.create_oval(pad, pad, self._th - pad, self._th - pad,
                             outline=BORDER, fill=SURFACE_ALT)

        knob = self._th - 2 * pad
        x = self._tw - pad - knob if on else pad
        self.create_oval(x, pad, x + knob, pad + knob,
                         fill="#ffffff" if on else MUTED, outline="")


class ScrollFrame(ttk.Frame):
    """A vertically scrolling container; add children to `.body`."""

    def __init__(self, parent: tk.Misc, **kwargs) -> None:
        super().__init__(parent, **kwargs)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0, bd=0,
                                takefocus=0)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self._on_scroll)
        self.canvas.pack(side="left", fill="both", expand=True)

        self.body = ttk.Frame(self.canvas)
        self._window = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.body.bind("<Configure>", self._on_body)
        self.canvas.bind("<Configure>", self._on_canvas)
        self.canvas.bind("<Enter>", lambda _e: self._wheel(True))
        self.canvas.bind("<Leave>", lambda _e: self._wheel(False))
        self._bar_shown = False

    def _on_scroll(self, first: str, last: str) -> None:
        # Only take up space when there is actually something to scroll.
        needed = not (float(first) <= 0.0 and float(last) >= 1.0)
        if needed and not self._bar_shown:
            self.bar.pack(side="right", fill="y")
        elif not needed and self._bar_shown:
            self.bar.pack_forget()
        self._bar_shown = needed
        self.bar.set(first, last)

    def _on_body(self, _event=None) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas(self, event) -> None:
        self.canvas.itemconfigure(self._window, width=event.width)

    def _wheel(self, on: bool) -> None:
        if on:
            self.canvas.bind_all("<MouseWheel>", self._scroll)
        else:
            self.canvas.unbind_all("<MouseWheel>")

    def _scroll(self, event) -> None:
        if self._bar_shown:
            self.canvas.yview_scroll(-1 * (event.delta // 120), "units")


DWMWA_USE_IMMERSIVE_DARK_MODE = 20

# SetWindowPos flags: repaint the frame, change nothing else.
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010
_SWP_FRAMECHANGED = 0x0020


def dark_titlebar(window: tk.Misc) -> None:
    """Ask DWM for a dark title bar so the window frame matches the UI.

    The frame needs a repaint for the new attribute to show. Do NOT do that by
    withdrawing and re-showing the window: if anything sets the window
    transient in the gap, it stays withdrawn -- an invisible dialog that still
    holds a grab, so the app looks frozen. SetWindowPos with SWP_FRAMECHANGED
    repaints the frame without touching mapped state.
    """
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        if not hwnd:
            return
        flag = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(flag), ctypes.sizeof(flag),
        )
        ctypes.windll.user32.SetWindowPos(
            hwnd, 0, 0, 0, 0, 0,
            _SWP_NOSIZE | _SWP_NOMOVE | _SWP_NOZORDER | _SWP_NOACTIVATE
            | _SWP_FRAMECHANGED,
        )
    except (AttributeError, OSError, tk.TclError):
        pass


def own(window: tk.Misc, master: tk.Misc) -> None:
    """Mark `window` as a dialog belonging to `master`, when that is safe.

    Tk withdraws a transient window whenever its master is withdrawn, and
    AppLock's root window is permanently withdrawn (it lives in the tray). Made
    transient of it, a dialog exists but never becomes visible -- which for the
    first-run PIN dialog means the app hangs on a prompt nobody can see. So
    only claim the relationship when the master is actually on screen.
    """
    try:
        if master.winfo_exists() and master.winfo_viewable():
            window.transient(master)
    except tk.TclError:
        pass


def centre(window: tk.Misc, width: int, height: int) -> None:
    """Place a window centred-ish on screen, sized in design pixels."""
    window.update_idletasks()
    width, height = px(width), px(height)
    screen_w = window.winfo_screenwidth()
    screen_h = window.winfo_screenheight()
    height = min(height, screen_h - px(60))
    x = max(0, (screen_w - width) // 2)
    y = max(0, (screen_h - height) // 3)
    window.geometry(f"{width}x{height}+{x}+{y}")


def separator(parent: tk.Misc, **pack_kwargs) -> tk.Frame:
    line = tk.Frame(parent, height=max(1, px(1)), bg=BORDER)
    line.pack(fill="x", **pack_kwargs)
    return line
