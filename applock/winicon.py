"""Pull the icon out of an .exe so the lock screen shows the real app.

Pure ctypes against shell32/user32/gdi32 -- no pywin32 dependency. Every entry
point degrades to a generated letter tile if anything goes wrong, so callers
never have to guard against a missing icon.
"""

from __future__ import annotations

import ctypes
import functools
from ctypes import wintypes
from typing import Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

DIB_RGB_COLORS = 0
BI_RGB = 0


class ICONINFO(ctypes.Structure):
    _fields_ = [
        ("fIcon", wintypes.BOOL),
        ("xHotspot", wintypes.DWORD),
        ("yHotspot", wintypes.DWORD),
        ("hbmMask", wintypes.HBITMAP),
        ("hbmColor", wintypes.HBITMAP),
    ]


class BITMAP(ctypes.Structure):
    _fields_ = [
        ("bmType", wintypes.LONG),
        ("bmWidth", wintypes.LONG),
        ("bmHeight", wintypes.LONG),
        ("bmWidthBytes", wintypes.LONG),
        ("bmPlanes", wintypes.WORD),
        ("bmBitsPixel", wintypes.WORD),
        ("bmBits", ctypes.c_void_p),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", wintypes.DWORD * 3),
    ]


shell32.ExtractIconExW.argtypes = [
    wintypes.LPCWSTR, ctypes.c_int,
    ctypes.POINTER(wintypes.HICON), ctypes.POINTER(wintypes.HICON), wintypes.UINT,
]
shell32.ExtractIconExW.restype = wintypes.UINT
user32.GetIconInfo.argtypes = [wintypes.HICON, ctypes.POINTER(ICONINFO)]
user32.GetIconInfo.restype = wintypes.BOOL
user32.DestroyIcon.argtypes = [wintypes.HICON]
gdi32.GetObjectW.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p]
gdi32.GetDIBits.argtypes = [
    wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
    ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), wintypes.UINT,
]
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]

_PALETTE = [
    (91, 124, 250), (236, 110, 76), (46, 178, 137), (198, 105, 214),
    (232, 168, 56), (86, 178, 214), (226, 92, 130), (126, 138, 232),
]


def _bitmap_to_rgba(hbitmap: int) -> Optional[Image.Image]:
    bmp = BITMAP()
    if not gdi32.GetObjectW(hbitmap, ctypes.sizeof(BITMAP), ctypes.byref(bmp)):
        return None
    width, height = int(bmp.bmWidth), int(bmp.bmHeight)
    if width <= 0 or height <= 0:
        return None

    info = BITMAPINFO()
    info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    info.bmiHeader.biWidth = width
    info.bmiHeader.biHeight = -height  # negative => top-down rows
    info.bmiHeader.biPlanes = 1
    info.bmiHeader.biBitCount = 32
    info.bmiHeader.biCompression = BI_RGB

    buffer = (ctypes.c_ubyte * (width * height * 4))()
    hdc = user32.GetDC(None)
    try:
        copied = gdi32.GetDIBits(
            hdc, hbitmap, 0, height, ctypes.byref(buffer),
            ctypes.byref(info), DIB_RGB_COLORS,
        )
    finally:
        user32.ReleaseDC(None, hdc)
    if not copied:
        return None
    return Image.frombuffer("RGBA", (width, height), bytes(buffer), "raw", "BGRA", 0, 1)


def _hicon_to_image(hicon: int) -> Optional[Image.Image]:
    info = ICONINFO()
    if not user32.GetIconInfo(hicon, ctypes.byref(info)):
        return None
    try:
        image = _bitmap_to_rgba(info.hbmColor) if info.hbmColor else None
        if image is None:
            return None
        # 32bpp icons carry their own alpha; older ones are fully opaque here
        # and need the AND-mask turned into transparency.
        if not image.getchannel("A").getbbox() and info.hbmMask:
            mask_img = _bitmap_to_rgba(info.hbmMask)
            if mask_img is not None:
                mask = mask_img.convert("L").point(lambda v: 0 if v > 127 else 255)
                mask = mask.resize(image.size)
                image.putalpha(mask)
            else:
                image.putalpha(255)
        return image
    finally:
        for handle in (info.hbmColor, info.hbmMask):
            if handle:
                gdi32.DeleteObject(handle)


@functools.lru_cache(maxsize=256)
def extract_icon(exe_path: str, size: int = 64) -> Optional[Image.Image]:
    """Return the .exe's icon as an RGBA image, or None if it has none."""
    if not exe_path:
        return None
    large = wintypes.HICON()
    small = wintypes.HICON()
    try:
        found = shell32.ExtractIconExW(
            exe_path, 0, ctypes.byref(large), ctypes.byref(small), 1,
        )
    except OSError:
        return None
    if not found:
        return None
    handle = large.value or small.value
    if not handle:
        return None
    try:
        image = _hicon_to_image(handle)
    except Exception:
        image = None
    finally:
        for h in (large.value, small.value):
            if h:
                user32.DestroyIcon(h)
    if image is None:
        return None
    return image.resize((size, size), Image.LANCZOS)


def _pick_colour(seed: str) -> Tuple[int, int, int]:
    return _PALETTE[sum(seed.encode("utf-8")) % len(_PALETTE)]


def letter_tile(name: str, size: int = 64) -> Image.Image:
    """Rounded tile with the app's initial -- the fallback icon."""
    letter = (name.strip()[:1] or "?").upper()
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        (0, 0, size - 1, size - 1), radius=size // 4, fill=_pick_colour(name) + (255,),
    )
    try:
        font = ImageFont.truetype("segoeui.ttf", int(size * 0.5))
    except OSError:
        font = ImageFont.load_default()
    box = draw.textbbox((0, 0), letter, font=font)
    draw.text(
        ((size - (box[2] - box[0])) / 2 - box[0], (size - (box[3] - box[1])) / 2 - box[1]),
        letter, font=font, fill=(255, 255, 255, 255),
    )
    return image


def app_image(exe_path: str, name: str, size: int = 64) -> Image.Image:
    """Best available image for an app: real icon, else a letter tile."""
    try:
        icon = extract_icon(exe_path, size)
    except Exception:
        icon = None
    return icon if icon is not None else letter_tile(name, size)


# Windows picks a taskbar icon from a real .ico, and Tk's iconphoto does not
# reliably reach it. Writing one out once gives the window a proper identity.
ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def ensure_ico(path, refresh: bool = False):
    """Write AppLock's padlock as a multi-resolution .ico. Returns the path."""
    from pathlib import Path
    path = Path(path)
    try:
        if path.exists() and not refresh and path.stat().st_size > 0:
            return path
        path.parent.mkdir(parents=True, exist_ok=True)
        master = shield_icon(256)
        master.save(path, format="ICO", sizes=ICO_SIZES)
        return path
    except (OSError, ValueError):
        return None


def shield_icon(size: int = 64, locked: bool = True) -> Image.Image:
    """The padlock used for the tray icon and window icon."""
    scale = 4
    big = size * scale
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    accent = (91, 124, 250, 255) if locked else (130, 138, 150, 255)

    body = (big * 0.18, big * 0.44, big * 0.82, big * 0.88)
    draw.rounded_rectangle(body, radius=big * 0.12, fill=accent)

    shackle_w = big * 0.09
    if locked:
        draw.arc(
            (big * 0.30, big * 0.16, big * 0.70, big * 0.62),
            start=180, end=360, fill=accent, width=int(shackle_w),
        )
    else:
        draw.arc(
            (big * 0.44, big * 0.14, big * 0.84, big * 0.60),
            start=180, end=330, fill=accent, width=int(shackle_w),
        )

    keyhole = big * 0.07
    cx, cy = big * 0.5, big * 0.62
    draw.ellipse((cx - keyhole, cy - keyhole, cx + keyhole, cy + keyhole),
                 fill=(255, 255, 255, 235))
    draw.rounded_rectangle(
        (cx - keyhole * 0.5, cy, cx + keyhole * 0.5, cy + keyhole * 2.1),
        radius=keyhole * 0.5, fill=(255, 255, 255, 235),
    )
    return image.resize((size, size), Image.LANCZOS)
