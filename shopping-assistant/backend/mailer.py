"""
Sends the emails the site needs (one-time codes). Pick how with the EMAIL_MODE environment variable:

  console  (default) Prints the email in the backend terminal. Free, instant, perfect for development.
  smtp     Sends through an SMTP server, for example Gmail with an app password.
             SMTP_HOST, SMTP_PORT (587 default), SMTP_USER, SMTP_PASSWORD, EMAIL_FROM
             (set SMTP_STARTTLS=0 only for a local test server that has no TLS)
  resend   Sends through Resend's web API. RESEND_API_KEY, EMAIL_FROM
             (Resend only delivers to other people once you've verified a domain you own.)

Sending never raises an error to the caller: a failure is printed and the request carries on, so a
mail problem can't crash the API.
"""
import os
import smtplib
from email.message import EmailMessage

import requests


def send_email(to: str, subject: str, body: str) -> None:
    mode = os.getenv("EMAIL_MODE", "console").lower()
    try:
        if mode == "smtp":
            _send_smtp(to, subject, body)
        elif mode == "resend":
            _send_resend(to, subject, body)
        else:
            _send_console(to, subject, body)
    except Exception as exc:  # network trouble, bad password, and so on
        print(f"[email] FAILED to send to {to}: {exc}")


def _send_console(to, subject, body):
    line = "=" * 60
    print(f"\n{line}\n[email: console mode]  To: {to}\nSubject: {subject}\n\n{body}\n{line}\n", flush=True)


def _send_smtp(to, subject, body):
    host = os.environ["SMTP_HOST"]
    port = int(os.getenv("SMTP_PORT", "587"))
    user = os.getenv("SMTP_USER", "")
    sender = os.getenv("EMAIL_FROM") or user
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, to, subject
    msg.set_content(body)
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=15) as server:
            if user:
                server.login(user, os.getenv("SMTP_PASSWORD", ""))
            server.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=15) as server:
            if os.getenv("SMTP_STARTTLS", "1") != "0":
                server.starttls()
            if user:
                server.login(user, os.getenv("SMTP_PASSWORD", ""))
            server.send_message(msg)


def _send_resend(to, subject, body):
    r = requests.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {os.environ['RESEND_API_KEY']}"},
        json={"from": os.environ["EMAIL_FROM"], "to": [to], "subject": subject, "text": body},
        timeout=15,
    )
    r.raise_for_status()