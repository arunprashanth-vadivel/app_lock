"""Store a secret that AppLock has to be able to read back.

The PIN is hashed, because AppLock only ever needs to *check* it. A Gmail app
password is different: AppLock must hand the real thing to Google's SMTP
server, so it cannot be hashed. Windows DPAPI is the right tool -- the blob can
only be decrypted by the same Windows user on the same machine, so copying
config.json to another PC gets an attacker nothing.
"""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
from typing import Optional

_crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

CRYPTPROTECT_UI_FORBIDDEN = 0x01
# Tying the blob to a purpose means a blob lifted from elsewhere will not
# decrypt here, even under the same user account.
_ENTROPY = b"AppLock/mail-password/v1"


class _BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD),
                ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> _BLOB:
    buf = ctypes.create_string_buffer(data, len(data))
    return _BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))


def _bytes(blob: _BLOB) -> bytes:
    return ctypes.string_at(blob.pbData, blob.cbData)


def _free(blob: _BLOB) -> None:
    if blob.pbData:
        _kernel32.LocalFree(blob.pbData)


_crypt32.CryptProtectData.argtypes = [
    ctypes.POINTER(_BLOB), wintypes.LPCWSTR, ctypes.POINTER(_BLOB),
    ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_BLOB),
]
_crypt32.CryptProtectData.restype = wintypes.BOOL
_crypt32.CryptUnprotectData.argtypes = [
    ctypes.POINTER(_BLOB), ctypes.POINTER(wintypes.LPWSTR), ctypes.POINTER(_BLOB),
    ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_BLOB),
]
_crypt32.CryptUnprotectData.restype = wintypes.BOOL


def protect(plaintext: str) -> Optional[str]:
    """Encrypt for this Windows user. Returns base64, or None if it failed."""
    if not plaintext:
        return ""
    data_in = _blob(plaintext.encode("utf-8"))
    entropy = _blob(_ENTROPY)
    data_out = _BLOB()
    ok = _crypt32.CryptProtectData(
        ctypes.byref(data_in), "AppLock", ctypes.byref(entropy),
        None, None, CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(data_out),
    )
    if not ok:
        return None
    try:
        return base64.b64encode(_bytes(data_out)).decode("ascii")
    finally:
        _free(data_out)


def unprotect(token: str) -> Optional[str]:
    """Decrypt what protect() produced. None if it cannot be read back."""
    if not token:
        return ""
    try:
        raw = base64.b64decode(token)
    except (ValueError, TypeError):
        return None
    data_in = _blob(raw)
    entropy = _blob(_ENTROPY)
    data_out = _BLOB()
    ok = _crypt32.CryptUnprotectData(
        ctypes.byref(data_in), None, ctypes.byref(entropy),
        None, None, CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(data_out),
    )
    if not ok:
        return None
    try:
        return _bytes(data_out).decode("utf-8", errors="replace")
    finally:
        _free(data_out)
