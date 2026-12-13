from __future__ import annotations

import logging
import smtplib
import ssl
from abc import ABC, abstractmethod
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import List

import requests

from .config import AppConfig, EmailSettings, TelegramSettings
from .formatter import subject, to_email_html, to_email_text, to_telegram_html
from .models import Alert

log = logging.getLogger(__name__)


class Notifier(ABC):
    @abstractmethod
    def send(self, alerts: List[Alert]) -> None:
        raise NotImplementedError


class TelegramNotifier(Notifier):
    def __init__(self, settings: TelegramSettings) -> None:
        self.settings = settings
        self.endpoint = f"https://api.telegram.org/bot{settings.bot_token}/sendMessage"

    def send(self, alerts: List[Alert]) -> None:
        for alert in alerts:
            try:
                response = requests.post(
                    self.endpoint,
                    data={
                        "chat_id": self.settings.chat_id,
                        "text": to_telegram_html(alert),
                        "parse_mode": "HTML",
                        "disable_web_page_preview": "false",
                    },
                    timeout=20,
                )
                if not response.ok:
                    log.error("Telegram error %s: %s", response.status_code, response.text[:300])
            except requests.RequestException as exc:
                log.error("Telegram request failed: %s", exc)


class EmailNotifier(Notifier):
    def __init__(self, settings: EmailSettings) -> None:
        self.settings = settings

    def send(self, alerts: List[Alert]) -> None:
        if not alerts:
            return
        message = MIMEMultipart("alternative")
        message["Subject"] = subject(alerts)
        message["From"] = self.settings.user
        message["To"] = self.settings.recipient
        message.attach(MIMEText(to_email_text(alerts), "plain", "utf-8"))
        message.attach(MIMEText(to_email_html(alerts), "html", "utf-8"))
        try:
            with smtplib.SMTP_SSL(self.settings.smtp_host, self.settings.smtp_port, context=ssl.create_default_context()) as smtp:
                smtp.login(self.settings.user, self.settings.app_password)
                smtp.sendmail(self.settings.user, [self.settings.recipient], message.as_string())
            log.info("Email digest sent to %s", self.settings.recipient)
        except (smtplib.SMTPException, OSError) as exc:
            log.error("Email send failed: %s", exc)


def build_notifiers(config: AppConfig) -> List[Notifier]:
    notifiers: List[Notifier] = []
    if config.telegram.enabled:
        if config.telegram.bot_token and config.telegram.chat_id:
            notifiers.append(TelegramNotifier(config.telegram))
        else:
            log.info("Telegram skipped: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set")
    if config.email.enabled:
        if config.email.user and config.email.app_password and config.email.recipient:
            notifiers.append(EmailNotifier(config.email))
        else:
            log.info("Email skipped: SMTP_USER / SMTP_APP_PASSWORD not set")
    return notifiers
