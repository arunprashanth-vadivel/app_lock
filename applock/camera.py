"""Grab a single still from the webcam.

Uses pygrabber (DirectShow) rather than OpenCV on purpose: OpenCV insists on
numpy>=2, and forcing that upgrade on a machine breaks unrelated projects.
pygrabber needs only comtypes and works with whatever numpy is already there.

Everything degrades quietly. A failed capture must never stop the PIN prompt
from doing its job.
"""

from __future__ import annotations

import ctypes
import threading
import time
from pathlib import Path
from typing import List, Optional, Tuple

# Only one capture at a time: DirectShow does not like two graphs fighting over
# the same device, and a burst of wrong PINs could ask for several at once.
_camera_lock = threading.Lock()

_ole32 = ctypes.WinDLL("ole32", use_last_error=True)
_ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
_ole32.CoInitializeEx.restype = ctypes.c_long

_COINIT_APARTMENTTHREADED = 0x2
_S_OK = 0
_S_FALSE = 1


class _Com:
    """Initialise COM for the calling thread.

    DirectShow is COM, and COM is per-thread. Captures deliberately run on a
    worker thread so the PIN prompt never pauses, and that thread starts with
    no COM at all -- which fails with "CoInitialize has not been called".
    Importing comtypes does not help: it initialises COM only for whichever
    thread imported it, usually the UI thread.
    """

    def __enter__(self) -> "_Com":
        self._uninit = False
        try:
            hr = _ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED)
        except OSError:
            return self
        # S_OK: we initialised it. S_FALSE: already initialised on this thread,
        # but our reference still has to be balanced. Anything else (notably
        # RPC_E_CHANGED_MODE, a thread already in another apartment) means we
        # must not tear it down.
        self._uninit = hr in (_S_OK, _S_FALSE)
        return self

    def __exit__(self, *_exc) -> bool:
        if self._uninit:
            try:
                _ole32.CoUninitialize()
            except OSError:
                pass
        return False


def available() -> bool:
    try:
        import pygrabber.dshow_graph  # noqa: F401
    except Exception:
        return False
    return True


def list_cameras() -> List[str]:
    try:
        with _Com():
            from pygrabber.dshow_graph import FilterGraph
            return list(FilterGraph().get_input_devices())
    except Exception:
        return []


def capture(path: Path, device: int = 0, warmup: float = 0.6,
            timeout: float = 8.0, quality: int = 85) -> Tuple[bool, str]:
    """Save one frame as JPEG. Returns (ok, message-for-a-human).

    `warmup` gives the sensor a moment to expose; without it the first frame
    off a cold webcam is usually black.
    """
    if not _camera_lock.acquire(timeout=timeout):
        return False, "The camera was already busy."

    try:
        # Everything COM-flavoured, including building and tearing down the
        # graph, has to happen inside this block.
        with _Com():
            graph = None
            try:
                from pygrabber.dshow_graph import FilterGraph
            except Exception as exc:
                return False, f"Camera support is not installed ({exc})."
            try:
                graph = FilterGraph()
                devices = graph.get_input_devices()
                if not devices:
                    return False, "No camera was found on this computer."
                if device >= len(devices):
                    device = 0

                holder = {}
                done = threading.Event()

                def on_frame(frame):
                    holder["frame"] = frame
                    done.set()

                graph.add_video_input_device(device)
                graph.add_sample_grabber(on_frame)
                graph.add_null_render()
                graph.prepare_preview_graph()
                graph.run()

                if warmup > 0:
                    time.sleep(warmup)
                graph.grab_frame()

                if not done.wait(timeout=timeout):
                    return False, "The camera did not return an image in time."

                frame = holder.get("frame")
                if frame is None:
                    return False, "The camera returned nothing."

                from PIL import Image
                image = Image.fromarray(frame[:, :, ::-1])   # DirectShow is BGR
                path.parent.mkdir(parents=True, exist_ok=True)
                image.save(path, "JPEG", quality=quality)
                return True, f"{image.width}x{image.height}"
            except Exception as exc:
                return False, f"Camera error: {type(exc).__name__}: {exc}"
            finally:
                if graph is not None:
                    try:
                        graph.stop()
                    except Exception:
                        pass
    finally:
        _camera_lock.release()


def looks_blank(path: Path) -> bool:
    """True if the frame is essentially black -- lens cover, or no exposure."""
    try:
        from PIL import Image
        with Image.open(path) as img:
            grey = img.convert("L")
            _, high = grey.getextrema()
            mean = sum(grey.getdata()) / (grey.width * grey.height)
        return high < 20 or mean < 5
    except Exception:
        return False
