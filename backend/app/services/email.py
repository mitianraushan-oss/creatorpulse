import logging
import smtplib
from email.message import EmailMessage
from typing import Protocol

from app.core.config import Settings

logger = logging.getLogger(__name__)


class Notifier(Protocol):
    def send(self, to: str, subject: str, body: str) -> bool: ...


class SmtpNotifier:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def send(self, to: str, subject: str, body: str) -> bool:
        message = EmailMessage()
        message["From"] = self.settings.alert_from_email
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        try:
            with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port, timeout=15) as smtp:
                if self.settings.smtp_use_tls:
                    smtp.starttls()
                if self.settings.smtp_username:
                    smtp.login(self.settings.smtp_username, self.settings.smtp_password)
                smtp.send_message(message)
        except (smtplib.SMTPException, OSError):
            logger.exception("Failed to send alert email", extra={"to": to})
            return False
        logger.info("Alert email sent", extra={"to": to, "subject": subject})
        return True


class LogNotifier:
    """Fallback used when SMTP is not configured."""

    def send(self, to: str, subject: str, body: str) -> bool:
        logger.info("Email (SMTP disabled)", extra={"to": to, "subject": subject, "body": body})
        return False


def get_notifier(settings: Settings) -> Notifier:
    return SmtpNotifier(settings) if settings.smtp_host else LogNotifier()
