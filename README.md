# AppLock

Lock Windows applications behind a PIN. AppLock sits in the system tray and
watches the process table; the moment a protected app launches it is frozen
before it can draw a window, and a PIN prompt appears. Correct PIN, the app
resumes. Wrong PIN or cancel, the app is closed.

## Install

Needs Python 3.9 or newer on your PATH.

```
install.bat
```

or manually:

```
python -m pip install -r requirements.txt
```

## Run

| What | How |
| --- | --- |
| Start with the manager window | `AppLock.bat`, or `python main.py` |
| Start silently into the tray | `Start AppLock (tray).vbs`, or `pythonw main.py --tray` |
| Remove it | `uninstall.bat` (asks for your PIN first) |

On first launch you choose a PIN and are shown a **recovery key**. Write it
down — it is the only way back in if you forget the PIN, and it is stored only
as a hash.

## Using it

**Add an app** — *Protected apps → Add app*. The list shows programs that
currently have a window open; flip *Include background processes* to see
everything, or *Browse for .exe* to pick an app that is not running. If the app
is already open, AppLock offers to close it so the lock takes effect at once.

**Tray menu** — open the manager, re-lock everything immediately, pause
protection, or quit. Pausing and quitting both ask for the PIN.

Matching is by executable name (`chrome.exe`), so a locked app stays locked
wherever it is launched from — Start menu, taskbar, desktop shortcut, another
program, or a copy in a different folder.

### Settings

| Setting | Default | What it does |
| --- | --- | --- |
| Stay unlocked for | 300s | How long an app runs after a correct PIN before being challenged again. |
| Wrong attempts allowed | 3 | Failures before the app is closed and a cooldown starts. |
| Cooldown after failures | 30s | Every unlock is refused for this long once the limit is hit. |
| Scan interval | 0.25s | Lower catches apps faster, higher uses less CPU. |
| Re-lock as soon as the app closes | on | Otherwise the unlock lasts the full grace period. |
| Ask again when you switch back to a locked app | on | Locks on focus as well as on launch, so minimising an unlocked app is not a way back in. |
| Challenge apps already open at startup | on | Stops someone leaving an app open to sidestep the lock. |
| Keep an activity log | on | Blocks, unlocks and denials, viewable under *Security*. |
| Start AppLock with Windows | off | Per-user registry entry; no admin rights needed. |
| Photograph failed PIN attempts | off | Webcam photo of whoever fails the PIN, emailed via Gmail. Needs a Gmail App Password. |

Unlock grants live in memory only, so restarting AppLock or rebooting re-locks
everything.

## Where things are stored

```
%APPDATA%\AppLock\config.json    settings, protected apps, PIN and recovery key hashes
%APPDATA%\AppLock\activity.log   activity log
%APPDATA%\AppLock\frozen.json    which processes are currently suspended, so a
                                 crash cannot strand one frozen
%APPDATA%\AppLock\intruders\    photos of failed PIN attempts (newest 40)
```

The PIN and recovery key are stored as PBKDF2-HMAC-SHA256 digests (240,000
rounds, 16-byte random salt). Neither is recoverable from the file.

The Gmail app password cannot be hashed — SMTP needs the real thing — so it is
encrypted with Windows DPAPI instead, scoped to the logged-in user and to
AppLock's own entropy. `config.json` copied to another machine yields nothing.

## How it works

`applock/monitor.py` polls the process table on a background thread. When a
process whose executable is on the protected list appears, `psutil`'s
`suspend()` stops all of its threads immediately — this happens before the app
paints anything, so no window flashes on screen. The challenge is handed to the
Tk thread through a queue; the answer either resumes the process or kills its
whole tree. Multi-process apps like Chrome are handled as one unit: a single
PIN prompt covers every process sharing that executable name.

The same loop also watches the foreground window, so an app that is already
running is challenged when the user switches to it and its unlock has expired.
That path minimises the app's windows rather than suspending and killing it,
because the app is mid-session and refusing must not cost the user their work.
Minimised-ness is part of the tracked state: Windows keeps reporting a window
as foreground after it is minimised, so the handle alone never changes and a
restore would otherwise look like the user never left.

```
main.py        entry point
uninstall.bat  stops AppLock and removes its startup entry and settings
uninstall.py   what uninstall.bat actually runs; stdlib-only so it survives
               the packages being gone

applock/
  app.py       Tk root, tray icon, queue between watcher and UI
  monitor.py   process watcher, suspend/resume/kill, freeze journal
  config.py    settings, hashed credentials, unlock grants
  prompt.py    lock screen, setup and recovery dialogs
  gui.py       manager window and app picker
  theme.py     dark theme, DPI scaling, toggle and scroll widgets
  winicon.py   pulls real icons out of .exe files
  autostart.py start-with-Windows registry entry
  camera.py    single webcam still, via pygrabber/DirectShow
  mailer.py    Gmail SMTP with the photo attached
  dpapi.py     Windows-user-scoped encryption for the app password
  intruder.py  capture + email on a failed PIN, off the UI thread
```

## Limits worth knowing

This is a deterrent against casual access to your apps, not a security boundary
against someone with full control of your account:

- **No admin rights.** Apps running elevated cannot be suspended by a
  non-elevated AppLock. Run AppLock as administrator to cover those. The
  activity log records any app it could not suspend.
- **AppLock can be killed.** Ending the Python process from Task Manager stops
  protection. Blocking that needs a Windows service or kernel driver, which is
  out of scope here. Killing it cannot strand a frozen app, though: every
  suspend is journalled to disk and released on the next start, a sweep catches
  frozen apps nothing is waiting on, and an unanswered prompt times out.
- **Renaming dodges it.** Matching is by executable name, so a copy of
  `chrome.exe` renamed to something else is not recognised.
- **System processes are off-limits.** `explorer.exe`, `lsass.exe`, `svchost.exe`
  and friends are refused — locking them would make Windows unusable.
- **One instance at a time**, enforced with a named mutex. Launching again asks
  the running copy to surface its manager window rather than starting a second.
