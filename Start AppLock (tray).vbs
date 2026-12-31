' Start AppLock straight to the system tray, with no console window.
Set shell = CreateObject("WScript.Shell")
folder = Left(WScript.ScriptFullName, InStrRev(WScript.ScriptFullName, "\"))
shell.Run "pythonw """ & folder & "main.py"" --tray", 0, False
