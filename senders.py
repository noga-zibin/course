"""Sends login codes by text message and email.

The "log" provider writes codes to the server log: fine for development, useless for
real users. Real sending needs credentials: Twilio for SMS, the private Resend outbox for
email. See config.example.json.
"""

import logging
import os
from typing import Protocol

import httpx

from game_platform.config import EmailAuthConfig, SmsAuthConfig
from game_platform.outbound_mail import OutboundMail, QueueError
from game_platform.observability import timed_external

logger = logging.getLogger(__name__)


class SenderError(Exception):
    """The code couldn't be sent."""


class EmailRecipientRejected(SenderError):
    """The mail provider rejected the destination address."""


class PhoneRecipientRejected(SenderError):
    """The verification provider rejected the destination number."""


class CodeSender(Protocol):
    def send_login_code(self, destination: str, code: str) -> None:
        """Sends [code] to a phone number or email address. Raises [SenderError]."""
        ...


class LogSender:
    """Pretends to send by logging the code. For development only."""

    def send_login_code(self, destination: str, code: str) -> None:
        logger.info("login code for %s: %s", destination, code)

    def send_message(self, destination: str, subject: str, body: str, *, dedupe=None) -> None:
        logger.info("email to %s: %s", destination, subject)


class TwilioSender:
    """Sends texts through Twilio (https://www.twilio.com)."""

    def __init__(
        self, *, account_sid: str, auth_token: str, from_number: str
    ) -> None:
        self._account_sid = account_sid
        self._auth_token = auth_token
        self._from_number = from_number

    def send_login_code(self, destination: str, code: str) -> None:
        self.send_message(destination, f"Your game platform login code is {code}. It expires in 10 minutes.")

    def send_message(self, destination: str, body: str) -> None:
        try:
            response = httpx.post(
                f"https://api.twilio.com/2010-04-01/Accounts/{self._account_sid}/Messages.json",
                auth=(self._account_sid, self._auth_token),
                data={
                    "From": self._from_number,
                    "To": destination,
                    "Body": body,
                },
                timeout=10,
            )
        except httpx.HTTPError as error:
            raise SenderError(f"couldn't reach Twilio: {error}") from error
        if response.status_code >= 300:
            raise SenderError(f"Twilio refused to send: {response.text[:200]}")


class TwilioVoiceSender:
    """Send a six-digit verification code by automated phone call."""

    def __init__(self, *, account_sid, auth_token, from_number):
        self.sid = account_sid
        self.token = auth_token
        self.from_number = from_number

    def send_login_code(self, destination, code):
        if len(code) != 6 or not code.isascii() or not code.isdigit():
            raise SenderError("invalid verification code")

        spoken = ". ".join(code)
        twiml = (
            "<Response>"
            "<Say>Your BuildPlay login code is.</Say>"
            f"<Say>{spoken}.</Say>"
            f"<Say>Again. {spoken}.</Say>"
            "</Response>"
        )

        try:
            response = httpx.post(
                f"https://api.twilio.com/2010-04-01/Accounts/{self.sid}/Calls.json",
                auth=(self.sid, self.token),
                data={
                    "From": self.from_number,
                    "To": destination,
                    "Twiml": twiml,
                },
                timeout=10,
            )
        except httpx.HTTPError as exc:
            raise SenderError(
                "couldn't reach Twilio for phone verification"
            ) from exc

        if response.status_code >= 300:
            raise SenderError(
                "Twilio could not place the verification call"
            )


class TwilioVerifyClient:
    def __init__(self, *, account_sid: str, auth_token: str, service_sid: str):
        self.sid = account_sid
        self.token = auth_token
        self.service_sid = service_sid

    def _request(self, action: str, payload: dict[str, str]) -> dict:
        if not (self.sid and self.token and self.service_sid):
            raise SenderError("Twilio Verify credentials are not configured")
        try:
            with timed_external("sms"):
                result = httpx.post(
                    f"https://verify.twilio.com/v2/Services/{self.service_sid}/{action}",
                    auth=(self.sid, self.token),
                    data=payload,
                    timeout=10,
                )
        except httpx.HTTPError as exc:
            raise SenderError("Could not connect to Twilio Verify") from exc

        if result.status_code >= 300:
            if action == "VerificationCheck" and result.status_code == 404:
                return {"status": "expired"}
            try:
                details = result.json()
            except ValueError:
                details = {}
            if not isinstance(details, dict):
                details = {}
            code = details.get("code")
            logger.warning(
                "Twilio Verify rejected a request (HTTP %d, code %s)",
                result.status_code,
                code if type(code) is int and 10000 <= code <= 99999 else None,
            )
            if (
                action == "Verifications"
                and result.status_code == 400
                and code == 60200
                and details.get("message") == "Invalid parameter: To"
            ):
                raise PhoneRecipientRejected("Twilio Verify rejected the phone number")
            raise SenderError(
                f"Twilio Verify failed (HTTP {result.status_code})"
            )
        try:
            return result.json()
        except ValueError as exc:
            raise SenderError("Unexpected Twilio Verify response") from exc

    def start_verification(self, number: str, channel: str) -> None:
        if channel not in ("sms", "call"):
            raise SenderError("Unsupported verification channel")
        result = self._request(
            "Verifications", {"To": number, "Channel": channel}
        )
        if result.get("status") != "pending":
            raise SenderError("Twilio did not start the verification")

    def check_verification(self, number: str, code: str) -> bool:
        if not (len(code) == 6 and code.isascii() and code.isdigit()):
            return False
        result = self._request(
            "VerificationCheck", {"To": number, "Code": code}
        )
        return result.get("status") == "approved"


def make_verify_client(config: SmsAuthConfig) -> TwilioVerifyClient | None:
    if config.provider != "verify":
        return None
    return TwilioVerifyClient(
        account_sid=os.environ.get("TWILIO_ACCOUNT_SID")
            or config.twilio_account_sid,
        auth_token=os.environ.get("TWILIO_AUTH_TOKEN")
            or config.twilio_auth_token,
        service_sid=os.environ.get("TWILIO_VERIFY_SERVICE_SID")
            or config.twilio_verify_service_sid,
    )


class QueuedEmailSender:
    """Queue authentication and operational emails without waiting on SMTP."""

    def __init__(self):
        self.outbox = OutboundMail()

    def enqueue(self, destination, subject, body, reason, ttl=None, *, dedupe=None):
        try:
            options = {"key": dedupe} if dedupe else {}
            result = self.outbox.enqueue(reason, {"to": [destination], "subject": subject, "text": body},
                                         ttl=ttl, **options)
            if result["status"] == "failed":
                raise SenderError("Could not queue the email")
        except QueueError as exc:
            raise SenderError("Could not queue the email") from exc

    def send_login_code(self, destination: str, code: str) -> None:
        self.enqueue(
            destination, "BuildPlay — Sign-in code",
            f"Enter this code in BuildPlay to finish signing in.\n\n{code}\n\n"
            "It expires in 10 minutes. Keep it private.\n"
            "If you didn’t request this code, you can ignore this email.",
            "Login code", ttl=600,
        )

    def send_message(self, destination: str, subject: str, body: str, *, dedupe=None) -> None:
        if subject == "Your BuildPlay sign-in link":
            self.enqueue(destination, subject, body, "Sign-in link", ttl=900)
        else:
            self.enqueue(destination, subject, body, subject, dedupe=dedupe)


def make_sms_sender(config: SmsAuthConfig) -> CodeSender:
    if config.provider == "twilio":
        return TwilioSender(
            account_sid=os.environ.get("TWILIO_ACCOUNT_SID", config.twilio_account_sid),
            auth_token=os.environ.get("TWILIO_AUTH_TOKEN", config.twilio_auth_token),
            from_number=os.environ.get("TWILIO_FROM_NUMBER", config.twilio_from_number),
        )
    return LogSender()


def make_email_sender(config: EmailAuthConfig) -> CodeSender:
    if config.provider == "resend":
        return QueuedEmailSender()
    return LogSender()


def make_voice_sender(config: SmsAuthConfig) -> CodeSender:
    if config.provider != "twilio" or not config.twilio_voice_enabled:
        return LogSender()

    return TwilioVoiceSender(
        account_sid=os.environ.get("TWILIO_ACCOUNT_SID", config.twilio_account_sid),
        auth_token=os.environ.get("TWILIO_AUTH_TOKEN", config.twilio_auth_token),
        from_number=os.environ.get("TWILIO_FROM_NUMBER", config.twilio_from_number),
    )
