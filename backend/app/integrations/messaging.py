"""Outgoing messages.

Email goes to the local Mailpit inbox. SMS, WhatsApp and push use ``LocalMessenger``, which records what
would have been sent and contacts nobody. A real provider is added by writing one class and naming it in
the environment; nothing else in the application changes.
"""

import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

from app.core.config import settings


@dataclass(frozen=True)
class SendResult:
    status: str  # sent, simulated or failed
    provider: str
    error: str = ""


class Messenger(Protocol):
    def send(self, recipient: str, subject: str, body: str) -> SendResult: ...


class SmtpMessenger:
    def send(self, recipient: str, subject: str, body: str) -> SendResult:
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = settings.mail_from, recipient, subject.replace("\n", " ")
        message.set_content(body)
        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
                server.send_message(message)
        except (OSError, smtplib.SMTPException) as exc:
            return SendResult("failed", "smtp", str(exc)[:280])
        return SendResult("sent", "smtp")


class LocalMessenger:
    def __init__(self, channel: str) -> None:
        self.channel = channel

    def send(self, recipient: str, subject: str, body: str) -> SendResult:
        return SendResult("simulated", f"local-{self.channel}")


class NotConfigured:
    def __init__(self, name: str) -> None:
        self.name = name

    def send(self, recipient: str, subject: str, body: str) -> SendResult:
        return SendResult("failed", self.name, f"No adapter is installed for '{self.name}'")


def messenger(channel: str) -> Messenger:
    if channel == "email":
        return SmtpMessenger()
    provider = {"sms": settings.sms_provider, "whatsapp": settings.whatsapp_provider, "push": settings.push_provider}[channel]
    return LocalMessenger(channel) if provider == "local" else NotConfigured(provider)
