"""Send the intruder alert through Gmail.

Gmail will not accept an ordinary account password from SMTP. It needs a
16-character **App Password**, which requires 2-Step Verification to be on:
    Google Account -> Security -> 2-Step Verification -> App passwords

Everything here returns (ok, message) rather than raising, because the caller
is usually a background thread reacting to a failed PIN and must not blow up.
"""

from __future__ import annotations

import os
import smtplib
import socket
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587          # STARTTLS
SMTP_TIMEOUT = 25.0


def normalise_app_password(raw: str) -> str:
    """Google displays app passwords in four groups; the spaces are cosmetic."""
    return "".join((raw or "").split())


def describe_failure(exc: Exception) -> str:
    """Turn an SMTP exception into something worth reading."""
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return ("Google rejected the sign-in. Use a 16-character App Password, "
                "not your normal Google password, and check the address is "
                "the account that owns it.")
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return "The recipient address was refused. Check it for typos."
    if isinstance(exc, smtplib.SMTPSenderRefused):
        return "Gmail refused the sender address. It must match the account."
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return "Timed out reaching smtp.gmail.com -- check the connection."
    if isinstance(exc, (socket.gaierror, OSError)):
        return f"Could not reach smtp.gmail.com ({exc})."
    return f"{type(exc).__name__}: {exc}"


def send(address: str, app_password: str, to: str, subject: str, body: str,
         attachments: Optional[Sequence[Path]] = None) -> Tuple[bool, str]:
    """Send one mail. Returns (ok, message)."""
    address = (address or "").strip()
    to = (to or "").strip() or address
    password = normalise_app_password(app_password)

    if not address or not password:
        return False, "No Gmail address or app password has been set."
    if "@" not in address:
        return False, "That does not look like an email address."

    message = EmailMessage()
    message["From"] = address
    message["To"] = to
    message["Subject"] = subject
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid(domain="applock.local")
    message.set_content(body)

    for item in attachments or ():
        try:
            data = Path(item).read_bytes()
        except OSError:
            continue
        message.add_attachment(data, maintype="image", subtype="jpeg",
                               filename=Path(item).name)

    try:
        context = ssl.create_default_context()
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=SMTP_TIMEOUT) as smtp:
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
            smtp.login(address, password)
            smtp.send_message(message)
        return True, f"Sent to {to}."
    except Exception as exc:
        return False, describe_failure(exc)


def send_test(address: str, app_password: str, to: str,
              attachment: Optional[Path] = None) -> Tuple[bool, str]:
    body = (
        "This is a test message from AppLock.\n\n"
        "If you are reading this, alerts are configured correctly: when "
        "someone gets your PIN wrong, a photo will arrive here.\n\n"
        f"Computer: {os.environ.get('COMPUTERNAME', 'unknown')}\n"
        f"Windows user: {os.environ.get('USERNAME', 'unknown')}\n"
    )
    if attachment is not None:
        body += "\nA photo from the webcam is attached.\n"
    return send(address, app_password, to, "AppLock test message", body,
                [attachment] if attachment else None)


def send_alert(address: str, app_password: str, to: str, app_name: str,
               when: str, attempts: int, photo: Optional[Path],
               note: str = "") -> Tuple[bool, str]:
    body = (
        f"Someone entered the wrong PIN for {app_name}.\n\n"
        f"When: {when}\n"
        f"Wrong attempts: {attempts}\n"
        f"Computer: {os.environ.get('COMPUTERNAME', 'unknown')}\n"
        f"Windows user: {os.environ.get('USERNAME', 'unknown')}\n"
    )
    if note:
        body += f"\n{note}\n"
    body += ("\nA photo from the webcam is attached.\n" if photo
             else "\nNo photo could be taken.\n")
    return send(address, app_password, to,
                f"AppLock: failed PIN attempt on {app_name}", body,
                [photo] if photo else None)
