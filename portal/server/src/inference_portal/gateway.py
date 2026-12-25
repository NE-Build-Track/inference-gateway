"""The gateway's private port, with the one key that this portal holds."""

import json
from typing import Any
from urllib.parse import quote

import httpx2

from inference_portal.settings import Settings

SECONDS = 20


class Unreachable(Exception):
    """The gateway didn't answer, or didn't take this portal's own key. Holds a kind only."""


class UnknownId(Exception):
    """An ID that would name another call."""


class Gateway:
    def __init__(self, settings: Settings) -> None:
        self._http = httpx2.Client(
            base_url=settings.gateway_url,
            headers={"Authorization": f"Bearer {settings.gateway_key}"},
            timeout=SECONDS,
            # The key must go to the gateway only, whatever proxy the computer is set to use.
            trust_env=False,
            follow_redirects=False,
        )

    def close(self) -> None:
        self._http.close()

    def send(
        self,
        method: str,
        path: str,
        values: dict[str, str] | None = None,
        *,
        query: httpx2.QueryParams | None = None,
        body: bytes = b"",
        staff: str | None = None,
    ) -> httpx2.Response:
        for value in (values or {}).values():
            if value in (".", ".."):  # Part of a path that would name another call.
                raise UnknownId
        real = path.format(**{k: quote(v, safe="") for k, v in (values or {}).items()})
        headers = {"Content-Type": "application/json"} if body else {}
        if staff is not None:
            headers["X-Staff-Email"] = staff
        try:
            answer = self._http.request(method, real, params=query, content=body, headers=headers)
        except httpx2.HTTPError as exc:
            raise Unreachable(type(exc).__name__) from None
        if answer.status_code in (401, 403):  # About the portal's key, not about the person.
            raise Unreachable(f"key refused with {answer.status_code}")
        return answer

    def customer(self, *, email: str | None = None, user_id: str = "") -> dict[str, Any] | None:
        """A customer who may use the portal, by exact address or by ID."""
        if email is not None:
            body = json.dumps({"email": email}).encode()
            answer = self.send("POST", "/portal/users/find", body=body)
        else:
            answer = self.send("GET", "/portal/users/{user_id}", {"user_id": user_id})
        if answer.status_code == 404:
            return None
        if answer.status_code != 200:
            raise Unreachable(f"answered {answer.status_code}")
        found: dict[str, Any] = answer.json()
        return found
