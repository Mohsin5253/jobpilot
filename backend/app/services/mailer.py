"""Outgoing mail.

* Applications go out from the user's own mailbox (their MailAccount): Gmail through Google OAuth (gmail.send
  only), or any SMTP server with an app password (legacy). Never from a shared address. Without one, approving a
  draft opens it in the user's mail app instead. Sends from one mailbox are spaced at least SEND_SPACING_S apart, and
  only while the user's 'sending' consent is active.
* System mail (password resets, new-match alerts) uses the service's own SMTP settings (SMTP_*).
"""

import asyncio
import smtplib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import formataddr

from sqlalchemy import select

from app.config import settings
from app.db import session_scope
from app.logging import log
from app.models import Consent, MailAccount
from app.security import decrypt_secret
from app.services import gmail

Attachment = tuple[str, bytes, str]  # (filename, content, mime type)


@dataclass
class Sender:
    host: str
    port: int
    username: str | None
    password: str | None
    from_email: str
    from_name: str = ""
    provider: str = "smtp"  # smtp | gmail_oauth
    refresh_token: str | None = None


class MailNotConnected(RuntimeError):
    pass


class SendTooSoon(RuntimeError):
    """Another email left this mailbox less than SEND_SPACING_S ago."""

    def __init__(self, wait_s: int):
        super().__init__(f"To protect your mailbox, sends are spaced {settings.send_spacing_s} seconds apart. Try again in {wait_s} seconds.")
        self.wait_s = wait_s


def system_sender() -> Sender | None:
    if not settings.smtp_enabled:
        return None
    return Sender(settings.smtp_host or "", settings.smtp_port, settings.smtp_user, settings.smtp_password, settings.smtp_from or "", "JobPilot")


async def user_sender(user_id: uuid.UUID) -> Sender | None:
    async with session_scope() as s:
        acct = (await s.execute(select(MailAccount).where(MailAccount.user_id == user_id))).scalar_one_or_none()
    if acct is None:
        return None
    if acct.provider == "gmail_oauth":
        refresh = decrypt_secret(acct.refresh_token_enc or "")
        if refresh is None:
            log.warning("mail.undecryptable", user_id=str(user_id))
            return None
        return Sender(acct.host, acct.port, acct.username, None, acct.from_email, acct.from_name, provider="gmail_oauth", refresh_token=refresh)
    password = decrypt_secret(acct.password_enc or "")
    if password is None:  # the encryption key changed: the user has to reconnect
        log.warning("mail.undecryptable", user_id=str(user_id))
        return None
    return Sender(acct.host, acct.port, acct.username, password, acct.from_email, acct.from_name)


def _connect(sender: Sender) -> smtplib.SMTP:
    if sender.port == 465:
        smtp: smtplib.SMTP = smtplib.SMTP_SSL(sender.host, sender.port, timeout=30)
    else:
        smtp = smtplib.SMTP(sender.host, sender.port, timeout=30)
        smtp.starttls()
    if sender.username:
        smtp.login(sender.username, sender.password or "")
    return smtp


def _verify_sync(sender: Sender) -> None:
    with _connect(sender):
        pass


async def verify_login(sender: Sender) -> None:
    """Log in and out without sending anything; raises smtplib.SMTPException / OSError on failure."""
    await asyncio.to_thread(_verify_sync, sender)


def _build(sender: Sender, to: str, subject: str, body: str, reply_to: str | None, attachments: list[Attachment], cc: str | None) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = formataddr((sender.from_name, sender.from_email)) if sender.from_name else sender.from_email
    msg["To"] = to
    if cc:
        msg["Cc"] = cc
    msg["Subject"] = subject
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(body)
    for name, content, mime in attachments:
        maintype, subtype = mime.split("/", 1)
        msg.add_attachment(content, maintype=maintype, subtype=subtype, filename=name)
    return msg


def _send_sync(sender: Sender, msg: EmailMessage) -> None:
    with _connect(sender) as smtp:
        smtp.send_message(msg)


async def send_email(
    to: str, subject: str, body: str, *, sender: Sender, reply_to: str | None = None, attachments: list[Attachment] | None = None, cc: str | None = None
) -> None:
    msg = _build(sender, to, subject, body, reply_to, attachments or [], cc)
    if sender.provider == "gmail_oauth":
        await gmail.send_raw(sender.refresh_token or "", msg.as_bytes())
    else:
        await asyncio.to_thread(_send_sync, sender, msg)


async def send_as_user(user_id: uuid.UUID, to: str | None, subject: str, body: str, *, wait: bool = False, **kw) -> Sender:
    """Send from the user's own mailbox. Raises MailNotConnected when they haven't connected one (or withdrew the
    'sending' consent), and SendTooSoon inside the spacing window unless wait=True (background dispatch waits)."""
    async with session_scope() as s:
        # The row lock serialises concurrent sends from one mailbox, so the spacing holds across workers.
        acct = (await s.execute(select(MailAccount).where(MailAccount.user_id == user_id).with_for_update())).scalar_one_or_none()
        consented = (
            await s.execute(select(Consent.id).where(Consent.user_id == user_id, Consent.purpose == "sending", Consent.withdrawn_at.is_(None)))
        ).first()
        if acct is None or consented is None:
            raise MailNotConnected("Connect your email in Settings to send from your own address.")
        if acct.last_sent_at:
            gap = (datetime.now(UTC) - acct.last_sent_at).total_seconds()
            if gap < settings.send_spacing_s:
                if not wait:
                    raise SendTooSoon(int(settings.send_spacing_s - gap) + 1)
                await asyncio.sleep(settings.send_spacing_s - gap)
        sender = await user_sender(user_id)
        if sender is None:
            raise MailNotConnected("Reconnect your email in Settings: the saved connection can't be used any more.")
        await send_email(sender.from_email if to is None else to, subject, body, sender=sender, **kw)
        acct.last_sent_at = datetime.now(UTC)
    return sender


async def send_inbox_alert(user_id: uuid.UUID, subject: str, body: str) -> bool:
    """Opted-in match summaries have no external recipient, CC or attachments."""
    from app.models import Profile, User

    async with session_scope() as s:
        user = await s.get(User, user_id)
        profile = await s.scalar(select(Profile).where(Profile.user_id == user_id))
        if not user or user.is_demo or not profile or not (profile.preferences or {}).get("email_alerts"):
            return False
    try:
        await send_as_user(user_id, None, subject, body)
    except (MailNotConnected, SendTooSoon):
        return False
    return True


async def send_system_email(to: str, subject: str, body: str) -> bool:
    sender = system_sender()
    if sender is None:
        return False
    try:
        await send_email(to, subject, body, sender=sender)
        return True
    except (smtplib.SMTPException, OSError) as exc:
        log.warning("mail.system_failed", error=str(exc)[:200])
        return False
