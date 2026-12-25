"""The emails, sent through Resend or a service that answers as it does."""

from html import escape

import resend
from resend.exceptions import ResendError
from resend.http_client_requests import RequestsClient

from inference_portal.settings import Settings
from inference_portal.store import CODE_SECONDS

SECONDS = 10  # How long one email may take to hand over.


class MailError(Exception):
    """Holds a kind only: the service's own message can repeat the address."""


class Mailer:
    def __init__(self, settings: Settings) -> None:
        # The SDK keeps these for the whole process, and a process is one portal.
        resend.api_key = settings.resend_key
        resend.api_url = settings.resend_url or "https://api.resend.com"
        resend.default_http_client = RequestsClient(timeout=SECONDS)
        self.sender, self.name, self.site = settings.email_from, settings.name, settings.public_url

    def send_code(self, email: str, code: str) -> None:
        minutes = CODE_SECONDS // 60
        lines = [
            f"Your code to sign in to {self.name} is {code}.",
            f"Type it on the page where you asked for it, within {minutes} minutes.",
            f"If you didn't ask for it, ignore this email. Nobody at {self.name} will ask you "
            "for this code.",
        ]
        self._send(email, f"Your {self.name} sign-in code", lines)

    def send_invitation(self, email: str, link: str) -> None:
        """The link holds no secret: only who reads mail at this address can get in."""
        lines = [
            f"You have an account at {self.name}. With it you can call AI models from your own "
            "programs.",
            "Sign in here with this email address:",
            link,
            "We send you a code each time, so there is no password to choose.",
            "If you didn't expect this, ignore this email.",
        ]
        self._send(email, f"Your {self.name} account", lines, link)

    def _send(self, email: str, subject: str, lines: list[str], link: str | None = None) -> None:
        def shown(line: str) -> str:
            text = escape(line)
            return f'<a href="{text}">{text}</a>' if line == link else text

        try:
            resend.Emails.send(
                {
                    "from": self.sender,
                    "to": [email],
                    "subject": subject,
                    "text": "\n\n".join(lines),
                    "html": "".join(f"<p>{shown(line)}</p>" for line in lines),
                }
            )
        except ResendError as exc:
            raise MailError(f"{exc.error_type} {exc.code}") from None
