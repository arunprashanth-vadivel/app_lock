# AppLock — User Manual

AppLock puts a PIN in front of the applications you choose. It runs quietly in
your system tray and watches for programs starting up. When one of your
protected apps launches, AppLock freezes it before its window can appear and
asks for your PIN. Enter it and the app opens as normal. Get it wrong, or
cancel, and the app closes.

---

## Contents

1. [Installing](#1-installing)
2. [Starting AppLock](#2-starting-applock)
3. [First-run setup](#3-first-run-setup)
4. [Quick start: lock your first app](#4-quick-start-lock-your-first-app)
5. [The lock screen](#5-the-lock-screen)
6. [The manager window](#6-the-manager-window)
7. [Intruder alerts](#7-intruder-alerts)
8. [The tray icon](#8-the-tray-icon)
9. [Common tasks](#9-common-tasks)
10. [If you forget your PIN](#10-if-you-forget-your-pin)
11. [Where your data is kept](#11-where-your-data-is-kept)
12. [Troubleshooting](#12-troubleshooting)
13. [What AppLock cannot do](#13-what-applock-cannot-do)
14. [Uninstalling](#14-uninstalling)
15. [Quick reference](#15-quick-reference)

---

## 1. Installing

**You need:** Windows 10 or 11, and Python 3.9 or newer installed and on your
PATH.

Double-click **`install.bat`**. It downloads the three libraries AppLock needs
and tells you when it's done.

If you'd rather do it yourself, open a terminal in the AppLock folder and run:

```
python -m pip install -r requirements.txt
```

> If `install.bat` reports that Python isn't found, install Python from
> python.org and make sure you tick **"Add Python to PATH"** during setup.

---

## 2. Starting AppLock

There are two ways to start it, depending on whether you want to see the
manager window.

| File | What it does |
| --- | --- |
| **`AppLock.bat`** | Starts AppLock and opens the manager window. Use this normally. |
| **`Start AppLock (tray).vbs`** | Starts AppLock straight into the system tray with no window and no console. Use this once you're set up. |

Only one copy of AppLock runs at a time. Starting it again while it is already
running does not launch a second copy — it brings the existing one's manager
window to the front. That is the quickest way back into AppLock if you cannot
find the tray icon.

**To have AppLock start automatically when you sign in to Windows**, turn on
*Settings → Start AppLock with Windows*. This adds an entry for your user
account only and doesn't need administrator rights.

---

## 3. First-run setup

The very first time you start AppLock, it walks you through two screens.

### Choose a PIN

Enter your PIN twice. It must be **at least 4 characters**. It doesn't have to
be numbers — letters and symbols work too, and a longer PIN is a stronger one.

This is the PIN you'll type every time a locked app opens, so pick something
you can enter quickly but that someone watching over your shoulder won't guess.

### Save your recovery key

AppLock then shows you a 20-character recovery key, grouped for readability:

```
ABCD-EFGH-JKLM-NPQR-STUV
```

**Write this down or store it somewhere safe, away from this computer.** It is
the only way back into AppLock if you forget your PIN.

Use **Copy key** to put it on the clipboard if you want to paste it into a
password manager. The **Done** button stays greyed out until you flip the
toggle confirming you've saved it — this is deliberate.

You will not be shown this key again. AppLock stores only a scrambled version
of it and genuinely cannot recover the original.

---

## 4. Quick start: lock your first app

1. In the manager window, make sure you're on the **Protected apps** tab.
2. Click **+ Add app**.
3. A picker opens listing the programs that currently have a window open —
   your browser, your editor, and so on. Start typing in the search box to
   narrow the list.
4. Select the app you want and click **Lock this app** (double-clicking the row
   does the same thing).
5. If that app is running right now, AppLock asks **"Close it now?"**. Choose
   **Yes** so the lock takes effect straight away. Choosing No leaves the app
   open until you close it yourself.

The app now appears in your list with the state **Locked**. That's it — try
opening it.

### If your app isn't in the list

- **It's running but hidden** (no window, a background service, a tray-only
  app): turn on **Include background processes** to see everything running.
- **It isn't running at all**: click **Browse for .exe…** and navigate to the
  program file, usually somewhere under `C:\Program Files`.

### A note on how apps are matched

AppLock identifies apps by their program filename — `chrome.exe`, `spotify.exe`
and so on. That means a locked app stays locked no matter how it's started:
Start menu, taskbar, desktop shortcut, a link in an email, or another program
launching it.

---

## 5. The lock screen

When you open a protected app, this appears instead of the app:

- The app's own icon and name, so you know what's asking
- A PIN box with an on-screen keypad
- **Unlock**, **Cancel**, and **Forgot PIN?**

You can type on your keyboard or use the keypad — both work. Press **Enter** to
submit, **Esc** to cancel.

| What you do | What happens |
| --- | --- |
| Enter the correct PIN | The app resumes and opens normally |
| Enter a wrong PIN | The window shakes and tells you how many tries are left |
| Click **Cancel**, press Esc, or close the window | The app is closed |
| Use up all your attempts (3 by default) | The app is closed **and** every unlock is refused for the next 30 seconds |

During that cooldown the lock screen still appears if you try to open something,
but it's greyed out with a countdown. Waiting it out is the only option — closing
and reopening the prompt does not reset it.

### How long an unlock lasts

Once unlocked, an app keeps running. By default it re-locks the moment you close
its last window, so opening it again asks for the PIN again. There's also a
time limit — 5 minutes by default — after which it re-locks even if you left it
open. Both are adjustable; see [Settings](#settings-tab).

### Minimising is not a way around the lock

AppLock does not only watch for apps *starting*. Once an app's unlock has run
out, switching back to it — from the taskbar, Alt+Tab, anywhere — minimises it
again and asks for your PIN. Without that, unlocking an app once and minimising
it instead of closing it would leave a way straight back in.

Two things this deliberately does **not** do:

- It never interrupts an app you are already working in. The question is only
  asked when you switch *to* a locked app, never while you stay in it.
- Cancelling never closes the app. A running app just stays minimised and
  locked, so nothing you had unsaved is lost. (Cancelling at *launch* is
  different — there the app never opened, so it is closed.)

You can turn this off with *Settings → Ask again when you switch back to a
locked app*, which leaves AppLock locking only at launch.

### Apps that open several windows at once

Browsers like Chrome and Edge run a dozen or more processes behind the scenes.
AppLock treats them as one app: you get **one** PIN prompt, and answering it
covers the whole thing.

---

## 6. The manager window

This is where you decide what's protected and how AppLock behaves. Closing it
with the **X** does *not* quit AppLock — the window just hides and protection
carries on. Reopen it from the tray icon.

### The header

Across the top you'll see:

- **Protection active** (green) or **Protection paused** (red)
- A running tally: how many apps are protected, how many launches have been
  blocked, and how many unlocks you've done this session
- **Pause protection** / **Resume protection**

### Protected apps tab

Your list of locked apps, with a **State** column showing one of:

| State | Meaning |
| --- | --- |
| **Locked** | Armed. Opening this app will ask for the PIN. |
| **Unlocked – 4:32** | Currently unlocked, with time remaining before it re-locks. |
| **Disabled** | Still in your list, but not being enforced. |

The buttons act on whichever app you've selected:

| Button | What it does | Asks for PIN? |
| --- | --- | --- |
| **+ Add app** | Opens the app picker | No |
| **Lock now** | Cancels the current unlock, minimises the app's windows, and arms the lock again immediately. With nothing selected, does this for **everything**. | No |
| **Disable** | Toggles the selected app between enabled and disabled. | Only when disabling |
| **Remove** | Takes the app off the list entirely. | Yes |

> The **Disable** button always reads "Disable", but it toggles — pressing it on
> an already-disabled app switches it back on.

### Settings tab

Changes save as soon as you make them.

| Setting | Default | Range | What it means |
| --- | --- | --- | --- |
| **Stay unlocked for** | 300 seconds | 10 – 86400 | How long an app runs after a correct PIN before being challenged again. |
| **Wrong attempts allowed** | 3 | 1 – 10 | How many wrong PINs before the app is closed and a cooldown starts. |
| **Cooldown after failures** | 30 seconds | 5 – 3600 | How long every unlock is refused once you've used up your attempts. |
| **Scan interval** | 0.25 seconds | 0.1 – 3.0 | How often AppLock checks for newly started programs. Lower catches apps faster; higher is gentler on your CPU. |
| **Re-lock as soon as the app closes** | On | — | Re-arms the lock the moment the app's last window closes. Turn off if you'd rather rely purely on the time limit. |
| **Challenge apps that were already open at startup** | On | — | When AppLock starts, it also asks about protected apps that are already running. Keep this on — it's what stops someone leaving an app open to get around the lock. |
| **Ask again when you switch back to a locked app** | On | — | Locks apps on focus, not just on launch. Turning it off means minimising an unlocked app lets you return to it with no PIN. |
| **Keep an activity log** | On | — | Records blocks, unlocks and denials so you can review them. |
| **Start AppLock with Windows** | Off | — | Starts AppLock automatically when you sign in. |

### Security tab

**Change PIN** — asks for your current PIN, then for the new one twice. This
also issues a **new recovery key**, which you'll be shown once. Your old
recovery key stops working immediately.

**New recovery key** — issues a fresh key without changing your PIN. Use this if
you think your written-down key has been seen by someone else. Requires your
current PIN, and the old key stops working.

**Activity** — a log of what AppLock has been doing, newest first:

```
[2026-09-18 15:37:35] AppLock started
[2026-09-18 15:37:37] Blocked launch of Notepad (pid 1084)
[2026-09-18 15:37:38] Unlocked Notepad
[2026-09-18 15:37:39] Re-locked notepad.exe (all instances closed)
```

**Refresh** reloads it; **Clear** deletes it after confirming.

---

## 7. Intruder alerts

AppLock can photograph whoever gets your PIN wrong and email you the picture.
It is **off by default** — set it up in *Settings → Intruder alerts*.

### What you need

- A webcam. AppLock shows which one it found at the bottom of the section.
- A Gmail account with **2-Step Verification** turned on.
- A Gmail **App Password** — a 16-character code, not your normal Google
  password. Google will not accept an account password over SMTP.

### Creating the App Password

1. Go to **Google Account → Security → 2-Step Verification** and turn it on if
   it is not already.
2. On the same page, open **App passwords**.
3. Create one named e.g. `AppLock`. Google shows 16 characters in four groups.
4. Paste it into **Gmail app password** and press **Save password**. The
   spaces do not matter.

You cannot see that code again in Google, so if you lose it just delete it
there and make a new one.

### Setting it up

| Field | What it is |
| --- | --- |
| **Photograph failed PIN attempts** | The master switch. |
| **Take the photo after this many wrong attempts** | `1` fires on the very first wrong PIN. Raise it if you fat-finger your own PIN often. |
| **Gmail address** | The account the alert is sent *from*. |
| **Gmail app password** | The 16-character code above. |
| **Send alerts to** | Where the alert goes. Blank means send to yourself. |
| **Also keep a copy on this PC** | Keeps each photo in `%APPDATA%\AppLock\intruders` (the most recent 40). |

Then press **Send test email**. It takes a photo, emails it, and tells you
exactly what happened. Do this before relying on it — a silent failure is
worse than no alert at all. **Test camera** checks just the webcam.

### What arrives

An email titled *"AppLock: failed PIN attempt on <app>"* with the photo
attached, and the time, the app, how many attempts, the computer name and the
Windows user.

### Good to know

- **Nothing is visible to the person at the keyboard.** No camera window
  appears and the prompt does not pause — the photo and the email happen on a
  background thread.
- **Your app password is encrypted** with your Windows account key (DPAPI)
  before it is written to `config.json`. Copying that file to another PC gives
  nothing usable. It is never written to the activity log.
- **A failure never blocks the lock.** No webcam, no internet, wrong password —
  the PIN prompt behaves exactly as normal and the problem is noted in
  *Security → Activity*.
- **The camera indicator light will flash** when a photo is taken. That is the
  hardware and cannot be suppressed.
- **One alert per prompt**, so a run of wrong guesses does not flood your inbox.

### Fair warning

If other people use this computer legitimately, it is worth telling them the
camera may photograph them at a locked app. Recording someone without their
knowledge is treated differently in different places, and this is a feature
worth being open about.

---

## 8. The tray icon

AppLock lives as a padlock in the notification area, near the clock. If you
can't see it, click the **^** arrow — Windows often hides new tray icons there.
You can drag it out to keep it visible.

The icon is blue when protection is active and grey when it's paused. Hovering
over it shows how many apps are protected.

**Double-click** opens the manager. **Right-click** gives you:

| Menu item | What it does | Asks for PIN? |
| --- | --- | --- |
| **Open AppLock** | Opens the manager window | No |
| **Lock everything now** | Cancels all active unlocks immediately | No |
| **Pause protection** / **Resume protection** | Stops or restarts locking | Yes, to pause |
| **Quit AppLock** | Shuts AppLock down completely | Yes |

While protection is paused, protected apps open freely and nothing is
challenged. Anything AppLock was holding frozen at that moment is released.

---

## 9. Common tasks

**Lock an app you've just installed** — *Protected apps → + Add app*. If it
isn't running, use **Browse for .exe…**.

**Stop locking an app for a while, but keep it on the list** — select it and
press **Disable**. Press **Disable** again later to re-arm it.

**Re-lock something immediately after using it** — select it and press **Lock
now**, or use **Lock everything now** from the tray. The app's windows are
minimised straight away and the PIN is needed to get back to them. Handy when
you're stepping away from your desk.

**Let someone borrow your computer without locking them out of everything** —
tray → **Pause protection**, enter your PIN. Resume it when you're back.

**Let someone use one specific locked app** — unlock it for them and set *Stay
unlocked for* to something long enough beforehand.

**Change how often you're asked** — raise *Stay unlocked for*, and turn off
*Re-lock as soon as the app closes* if you're being asked too frequently.

**Review who's been trying to open your apps** — *Security → Activity*. Blocked
launches and failed PIN attempts are all recorded there.

**Stop AppLock temporarily** — tray → **Quit AppLock**, PIN required. Start it
again from `AppLock.bat` or the `.vbs` file.

---

## 10. If you forget your PIN

1. On the lock screen, click **Forgot PIN?**. (On any other confirmation dialog
   the same option appears as **Use recovery key**.)
2. Type your 20-character recovery key. Dashes, spaces and capitalisation don't
   matter — `abcd efgh…` works as well as `ABCD-EFGH-…`.
3. Click **Verify**. You're taken straight to setting a new PIN.
4. A new recovery key is issued at the same time. Save it; the old one no longer
   works.

### If you've lost the recovery key too

There's no back door — the PIN and key are stored scrambled and cannot be read
back out. Your only option is to reset AppLock completely:

1. Quit AppLock (or end it from Task Manager if you can't get past the PIN).
2. Delete the file `%APPDATA%\AppLock\config.json`. Paste that path into File
   Explorer's address bar to find it.
3. Start AppLock again. It runs first-run setup from scratch.

This also erases your list of protected apps, so you'll need to add them again.

---

## 11. Where your data is kept

Everything lives in one folder. Paste this into File Explorer's address bar:

```
%APPDATA%\AppLock
```

| File | Contents |
| --- | --- |
| `config.json` | Your settings, your list of protected apps, and scrambled versions of your PIN and recovery key. |
| `activity.log` | The activity history shown on the Security tab. |
| `intruders\` | Photos of failed PIN attempts, newest 40 kept. Only if alerts are on. |

Your PIN and recovery key are stored as **PBKDF2-HMAC-SHA256** digests — 240,000
rounds with a random salt unique to your installation. Anyone reading
`config.json` learns which apps you've locked, but cannot work out your PIN from
it.

To move AppLock to another computer, copy the whole AppLock program folder and
this `%APPDATA%\AppLock` folder. Your PIN and settings come with it.

---

## 12. Troubleshooting

**A locked app opens without asking for the PIN.**
It's probably still within its unlock period — check the **State** column. Press
**Lock now** to re-arm it. Also check that protection isn't paused (the header
would say so) and that the app isn't showing as **Disabled**.

**A locked app briefly appears before the prompt shows.**
Lower **Scan interval** in Settings, for example to `0.1`. AppLock checks for new
programs on a timer, so a smaller interval catches launches sooner.

**AppLock says it couldn't close or freeze an app.**
That app is running with administrator rights, which a normal-privilege AppLock
can't touch. Right-click `AppLock.bat` and choose **Run as administrator** to
cover those apps. Check *Security → Activity* — AppLock records every app it
couldn't handle rather than failing silently.

**I can't add an app — it says it's a protected system process.**
Some Windows components can't be locked because doing so would make your
computer unusable. These include `explorer.exe`, `lsass.exe`, `svchost.exe`,
`csrss.exe`, `winlogon.exe`, `dwm.exe` and a handful of others.

**Test email says Google rejected the sign-in.**
You are using your normal Google password. Gmail needs a 16-character **App
Password** — see [Intruder alerts](#7-intruder-alerts). Check too that the
Gmail address is the account the App Password belongs to.

**Alerts are on but nothing arrives.**
Press **Send test email** in Settings; it reports the real reason. Check
*Security → Activity* for lines beginning `ALERT`. Common causes: the webcam is
in use by another app, there is no internet, or the alert threshold is higher
than the number of attempts allowed before the app closes.

**The photo is black.**
The lens cover is closed, or another program is holding the camera. AppLock
says so after **Test camera**.

**An app is frozen and will not respond.**
This should not happen, and AppLock actively repairs it. It records every app
it freezes to `%APPDATA%\AppLock\frozen.json`, so if AppLock is force-killed
mid-prompt, the next time it starts it releases whatever the previous run left
frozen. It also sweeps every few seconds for frozen apps nothing is waiting on,
and closes any prompt left unanswered for ten minutes. If you hit this anyway,
start AppLock — that alone releases the app. If AppLock will not start, run
`uninstall.bat`, which releases frozen apps before it removes anything.

**The tray icon has vanished.**
Click the **^** arrow next to the clock — Windows hides new tray icons by
default. Drag the padlock out to pin it in place. If it's genuinely gone,
AppLock has stopped; start it again.

**I can't find AppLock — is it even running?**
Just start it again. A second launch does not open a second copy; it tells the
running one to bring its manager window to the front. This is the easiest way
to get back to AppLock when the tray icon is hidden.

If instead you get **"AppLock is already running, but it is not responding"**,
the running copy is stuck. Open Task Manager, end the `python` or `pythonw`
process, and start AppLock again.

**Nothing happens when I double-click `AppLock.bat`.**
Open a terminal in the AppLock folder and run `python main.py` instead. Any
error will be printed rather than flashing past.

---

## 13. What AppLock cannot do

AppLock is a good deterrent against someone picking up your unlocked computer.
It is not a defence against a determined person who has full control of your
Windows account. Specifically:

- **AppLock can be stopped from Task Manager.** Ending the Python process stops
  protection. Preventing that would require a Windows service or driver. It
  cannot, however, leave one of your apps stranded frozen — see the frozen-app
  entry under [Troubleshooting](#12-troubleshooting).
- **Elevated apps need an elevated AppLock.** If a program runs as
  administrator and AppLock doesn't, AppLock can't freeze it. Run AppLock as
  administrator to cover those.
- **Renaming the program file gets around it.** Apps are matched by filename, so
  a copy of `chrome.exe` renamed to something else isn't recognised.
- **It doesn't lock files or folders.** AppLock stops applications from opening.
  It does not encrypt or hide your documents — someone can still open your files
  in a different program.
- **It's per-user.** AppLock protects the Windows account it's running under.
  Another user account on the same PC is unaffected.

For genuinely sensitive data, use full-disk encryption (BitLocker) and a strong
Windows sign-in password alongside AppLock.

---

## 14. Uninstalling

Double-click **`uninstall.bat`**.

It asks for your PIN first — uninstalling removes your protection, so it is
gated the same way quitting is. Your recovery key works here too. Then it:

1. Stops AppLock if it is running, releasing any app it was holding frozen.
2. Removes the Windows startup entry.
3. Deletes `%APPDATA%\AppLock` — your PIN, recovery key, locked-app list and
   activity log — after asking.
4. Checks whether anything else on this computer needs AppLock's Python
   packages (`psutil`, `pystray`, `Pillow`). Any that are still in use
   elsewhere are kept, and it tells you what needs them. Only packages nothing
   else depends on are offered for removal, and that still defaults to **no**.

   These are widely shared libraries — `Pillow` alone is used by gradio,
   streamlit, scikit-learn and others — so removing them to tidy up after
   AppLock would break unrelated projects. When in doubt, leave them.

One step is left to you: **delete the AppLock program folder yourself.** The
uninstaller is running from inside it and cannot remove the ground it stands on.

Your own applications are never touched — uninstalling AppLock does not remove
Chrome, or anything else you had locked.

### If you have forgotten your PIN and your recovery key

Delete `%APPDATA%\AppLock` in File Explorer, then run `uninstall.bat` again.
With no config file there is nothing left to verify against, so it proceeds.

### If Python is already gone

`uninstall.bat` notices and falls back to removing the startup entry and the
settings folder on its own. AppLock cannot run without Python anyway, so there
is nothing active to stop at that point.

---

## 15. Quick reference

### Keyboard

| Key | Where | Does |
| --- | --- | --- |
| **Enter** | Any PIN box | Submit |
| **Esc** | Lock screen | Cancel — closes the app being opened |
| **Esc** | Other PIN dialogs | Cancel the action |

### Defaults at a glance

| | |
| --- | --- |
| Minimum PIN length | 4 characters |
| Wrong attempts allowed | 3 |
| Cooldown after failures | 30 seconds |
| Unlock lasts | 5 minutes, or until the app closes |
| Scan interval | 0.25 seconds |
| Starts with Windows | Off |

### Intruder alerts at a glance

| | |
| --- | --- |
| Off by default | Turn on in *Settings → Intruder alerts* |
| Needs | A webcam and a Gmail **App Password** (not your Google password) |
| Fires | After the number of wrong attempts you choose, once per prompt |
| Photos kept | `%APPDATA%\AppLock\intruders`, newest 40 |
| Password storage | Encrypted with your Windows account key |

### Actions that require your PIN

- Removing an app from the list
- Disabling an app's lock
- Pausing protection
- Quitting AppLock
- Changing your PIN or issuing a new recovery key

### Actions that don't

- Opening the manager window
- Adding an app
- Re-locking apps (Lock now / Lock everything now)
- Re-enabling an app you'd disabled
- Changing settings

Anything that *weakens* protection asks for the PIN. Anything that tightens it
does not.
