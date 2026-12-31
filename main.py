"""AppLock - lock Windows applications behind a PIN.

    python main.py          start and open the manager window
    python main.py --tray   start silently into the system tray
"""

from __future__ import annotations

import sys

if sys.platform != "win32":
    raise SystemExit("AppLock only runs on Windows.")

from applock.app import main

if __name__ == "__main__":
    raise SystemExit(main())
