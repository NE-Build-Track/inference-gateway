"""What an operator sets. One image runs as either portal, and `PORTAL_KIND` says which."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, cast
from urllib.parse import urlsplit

from inference_portal.addresses import email_address

type Kind = Literal["staff", "customer"]
HERE = ("127.0.0.1", "localhost", "::1")


class SettingsError(ValueError):
    """Names the setting that is wrong, and never its value."""


@dataclass(frozen=True)
class Settings:
    kind: Kind
    public_url: str
    gateway_url: str
    gateway_key: str = field(repr=False)
    email_from: str
    resend_key: str = field(repr=False)
    resend_url: str | None = None
    staff: frozenset[str] = frozenset()
    database: str = "/data/portal.db"
    site: Path | None = None
    name: str = "Relaywell"
    api_url: str | None = None
    gateway_api_url: str | None = None
    customer_url: str | None = None

    @property
    def secure(self) -> bool:
        return self.public_url.startswith("https://")

    @property
    def session_seconds(self) -> int:
        return 12 * 3600 if self.kind == "staff" else 7 * 86400


def _origin(name: str, value: str) -> str:
    try:
        parts = urlsplit(value.rstrip("/"))
        port = "" if parts.port is None else f":{parts.port}"
    except ValueError:
        raise SettingsError(f"{name} must be an address such as https://example.com") from None
    host = f"[{parts.hostname}]" if ":" in (parts.hostname or "") else parts.hostname
    if parts.scheme not in ("http", "https") or not host or parts.path or parts.query:
        raise SettingsError(f"{name} must be an address such as https://example.com")
    if parts.username or parts.password:
        raise SettingsError(f"{name} must not hold a password")
    # A browser leaves the usual port out of the Origin it sends.
    usual = {"http": ":80", "https": ":443"}[parts.scheme]
    return f"{parts.scheme}://{host}{'' if port == usual else port}"


def _public(name: str, value: str) -> str:
    """Without HTTPS, anyone on the way could take a session or a key. This computer is safe."""
    origin = _origin(name, value)
    if origin.startswith("http://") and urlsplit(origin).hostname not in HERE:
        raise SettingsError(f"{name} must start with https:// unless it is this computer")
    return origin


def load(env: Mapping[str, str]) -> Settings:
    def needed(name: str) -> str:
        if value := env.get(name, "").strip():
            return value
        raise SettingsError(f"{name} is not set")

    kind = needed("PORTAL_KIND")
    if kind not in ("staff", "customer"):
        raise SettingsError("PORTAL_KIND must be staff or customer")
    public_url = _public("PORTAL_PUBLIC_URL", needed("PORTAL_PUBLIC_URL"))
    staff = frozenset[str]()
    api_url = None if kind == "staff" else _public("PORTAL_API_URL", needed("PORTAL_API_URL"))
    customers = env.get("PORTAL_CUSTOMER_URL", "").strip() if kind == "staff" else ""
    if kind == "staff":
        try:
            staff = frozenset(
                email_address(a) for a in needed("PORTAL_STAFF_EMAILS").split(",") if a.strip()
            )
        except ValueError:
            raise SettingsError(
                "PORTAL_STAFF_EMAILS must be email addresses with commas between them"
            ) from None
    models = None if kind == "staff" else needed("PORTAL_GATEWAY_API_URL")
    site, brand = env.get("PORTAL_SITE_DIR"), env.get("PORTAL_BRAND_FILE")
    return Settings(
        kind=cast(Kind, kind),
        public_url=public_url,
        gateway_url=_origin("PORTAL_GATEWAY_URL", needed("PORTAL_GATEWAY_URL")),
        gateway_key=needed("PORTAL_GATEWAY_KEY"),
        email_from=needed("PORTAL_EMAIL_FROM"),
        resend_key=needed("RESEND_API_KEY"),
        resend_url=env.get("RESEND_API_URL", "").strip().rstrip("/") or None,
        staff=staff,
        database=env.get("PORTAL_DATABASE") or Settings.database,
        site=Path(site) / kind if site else None,
        name=json.loads(Path(brand).read_text("utf-8"))["name"] if brand else Settings.name,
        api_url=api_url,
        gateway_api_url=None if models is None else _origin("PORTAL_GATEWAY_API_URL", models),
        customer_url=_public("PORTAL_CUSTOMER_URL", customers) if customers else None,
    )
