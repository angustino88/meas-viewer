"""Sends one e-mail through the mail server of the company, if this server is set up for it. Who
gets one, and when it is tried again, is in services/notifications.py.

The settings have the names that Lab Mango uses.
"""

import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, formatdate, parseaddr
from html import escape

from app.core.config import get_settings
from app.core.tls import tls_context

TIMEOUT = 10  # seconds
WHY = "You get this e-mail from Meadas. In Meadas, click your name to choose which e-mails you get."
SUBJECT = "[MEADAS]"  # each subject starts with it
AUTOMATIC = "This is an automated message, please do not reply."


class MailFailed(Exception):
    """The mail server could not take it now. It can be tried again."""


class MailRefused(Exception):
    """It will never arrive, for example because there is no such address."""


@dataclass
class Mail:
    id: str  # the same for each try, so that a mail server can see that it has it already
    to: str
    topic: str  # a short label
    title: str
    text: str
    place: str  # what comes behind the address of the page, such as #/admin


def available() -> bool:
    return bool(get_settings().email_host)


def is_address(text: str | None) -> bool:
    if not text or parseaddr(text)[1] != text or any(x.isspace() for x in text):
        return False
    name, _, domain = text.rpartition("@")
    return bool(name) and "@" not in name and "." in domain.strip(".")


def message(mail: Mail) -> EmailMessage:
    name, sender = parseaddr(get_settings().default_from_email)
    m = EmailMessage()
    m["From"], m["To"] = formataddr((name or "Meadas", sender)), mail.to
    m["Subject"] = " ".join([SUBJECT, *mail.title.split()])  # a line break would be a new header
    m["Date"], m["Message-ID"] = formatdate(), f"<{mail.id}@{sender.rpartition('@')[2]}>"
    m["Auto-Submitted"] = "auto-generated"  # so that no absence note answers
    link = f"{get_settings().public_url.rstrip('/')}/{mail.place}"
    parts = [mail.title, mail.text, f"Open Meadas: {link}", f"-- \n{WHY}\n{AUTOMATIC}"]
    m.set_content("\n\n".join(x for x in parts if x) + "\n")
    m.add_alternative(_html(mail, link), subtype="html")
    return m


def send(mail: Mail) -> None:
    """Raises MailFailed or MailRefused. The second can have the address in its text."""
    if not is_address(mail.to):
        raise MailRefused("There is no e-mail address.")
    s = get_settings()
    try:
        m = message(mail)
        with _connect() as server:
            if s.email_use_tls:
                server.starttls(context=tls_context())
            if s.email_host_user:
                server.login(s.email_host_user, s.email_host_password.get_secret_value())
            server.send_message(m)
    except smtplib.SMTPRecipientsRefused as e:
        code, said = next(iter(e.recipients.values()))
        reason = f"The mail server refused the address: {code} {_text(said)}"
        raise (MailRefused if code >= 500 else MailFailed)(reason) from e
    except smtplib.SMTPAuthenticationError as e:
        what = "EMAIL_HOST_USER or EMAIL_HOST_PASSWORD"
        raise MailFailed(f"The mail server refused {what}.") from e
    except smtplib.SMTPNotSupportedError as e:
        raise MailFailed(f"The mail server cannot do this: {e}") from e
    except smtplib.SMTPResponseException as e:
        raise MailFailed(f"The mail server said: {e.smtp_code} {_text(e.smtp_error)}") from e
    except OSError as e:  # also a certificate that is not valid, and all others of smtplib
        raise MailFailed(f"The mail server cannot be reached: {e}") from e
    except ValueError as e:
        raise MailRefused("The e-mail cannot be written.") from e


def _connect() -> smtplib.SMTP:
    s = get_settings()
    if s.email_use_ssl:
        return smtplib.SMTP_SSL(s.email_host, s.email_port, timeout=TIMEOUT, context=tls_context())
    return smtplib.SMTP(s.email_host, s.email_port, timeout=TIMEOUT)


def _text(said: bytes | str) -> str:
    return (said.decode("utf-8", "replace") if isinstance(said, bytes) else said)[:300]


def _html(mail: Mail, link: str) -> str:
    """Tables, and all styles in the elements: so Outlook shows it too."""
    title = escape(mail.title)
    table = '<table role="presentation" cellpadding="0" cellspacing="0" border="0" width='
    said = (
        f"""<tr><td style="padding:0 32px 12px;">
{table}"100%" style="background:#f4f6f8;border-left:3px solid #84909b;"><tr>
<td style="padding:12px 18px;font-size:15px;line-height:1.6;white-space:pre-line;">\
{escape(mail.text)}</td></tr></table></td></tr>"""
        if mail.text
        else ""
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light"><title>{title}</title></head>
<body style="margin:0;padding:0;background:#e4e8ec;color:#141b22;\
font-family:'Segoe UI',Arial,Helvetica,sans-serif;">
{table}"100%" style="background:#e4e8ec;"><tr><td align="center" style="padding:32px 12px;">
{table}"600" style="max-width:600px;width:100%;background:#ffffff;border:1px solid #ccd3da;">
<tr><td style="height:4px;line-height:4px;font-size:0;background:#087c88;">&nbsp;</td></tr>
<tr><td style="padding:22px 32px 0;">{table}"100%"><tr>
<td style="font-size:14px;font-weight:700;letter-spacing:.12em;">MEADAS</td>
<td align="right" style="font-size:12px;font-weight:600;color:#55616d;">{escape(mail.topic)}</td>
</tr></table></td></tr>
<tr><td style="padding:20px 32px 14px;">
<h1 style="margin:0;font-size:21px;line-height:1.35;">{title}</h1></td></tr>
{said}<tr><td style="padding:10px 32px 0;"><a href="{escape(link)}" style="display:inline-block;\
background:#087c88;color:#ffffff;text-decoration:none;font-weight:600;font-size:15px;\
padding:11px 22px;border-radius:4px;">Open Meadas</a></td></tr>
<tr><td style="padding:26px 32px 24px;"><p style="margin:0;padding-top:14px;\
border-top:1px solid #ccd3da;color:#55616d;font-size:12px;line-height:1.6;">
{WHY}<br>{AUTOMATIC}</p></td></tr>
</table></td></tr></table></body></html>
"""
