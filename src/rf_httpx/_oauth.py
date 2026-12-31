"""OAuth 2.0 for a client: fetch a token when it is needed, keep it, renew it, retry once on 401.

The token requests go through the client itself, so its TLS, proxy and timeout settings
apply and the requests appear in the log and in a HAR file (with credentials masked).
"""

from __future__ import annotations

import base64
import threading
import time
from collections.abc import Callable, Generator
from dataclasses import dataclass, field
from typing import Any

import httpx2

from ._redaction import redact_json_text, safe_url

GRANTS = ("client_credentials", "password", "refresh_token")
CLIENT_AUTH = ("basic", "body")
LEEWAY = 30.0  # renew this many seconds before the server says the token ends


class OAuth2Error(Exception):
    """The token endpoint refused or answered something unusable."""

    ROBOT_SUPPRESS_NAME = True


@dataclass
class OAuth2Settings:
    token_url: str
    grant_type: str
    client_id: str
    client_secret: str | None = None
    username: str | None = None
    password: str | None = None
    refresh_token: str | None = None
    scope: str | None = None
    audience: str | None = None
    client_auth: str = "basic"
    extra: dict[str, str] = field(default_factory=dict)

    def validate(self, where: str) -> None:
        if self.grant_type not in GRANTS:
            raise ValueError(
                f"{where}: grant_type must be one of {', '.join(GRANTS)}, got {self.grant_type!r}."
            )
        if self.client_auth not in CLIENT_AUTH:
            raise ValueError(
                f"{where}: client_auth must be basic or body, got {self.client_auth!r}."
            )
        need = {
            "client_credentials": ("client_secret",),
            "password": ("username", "password"),
            "refresh_token": ("refresh_token",),
        }[self.grant_type]
        missing = [name for name in need if not getattr(self, name)]
        if missing:
            raise ValueError(f"{where}: grant_type={self.grant_type} needs {', '.join(missing)}.")
        if not self.client_id:
            raise ValueError(f"{where}: client_id is required.")
        if not self.token_url:
            raise ValueError(f"{where}: token_url is required.")


class OAuth2Auth(httpx2.Auth):
    requires_request_body = True
    requires_response_body = True

    def __init__(
        self,
        settings: OAuth2Settings,
        clock: Callable[[], float] = time.monotonic,
        leeway: float = LEEWAY,
    ) -> None:
        self.settings = settings
        self._clock = clock
        self._leeway = leeway
        self.token: str | None = None
        self.token_type = "Bearer"
        self.expires_at: float | None = None
        self._margin = leeway  # how early to renew: never more than half of this token's life
        self.refresh_token = settings.refresh_token
        self._lock = threading.RLock()  # one thread renews the token while the others wait

    # ── state ────────────────────────────────────────────────────────────────

    def invalidate(self) -> None:
        self.token = None
        self.expires_at = None

    def _usable(self) -> bool:
        if self.token is None:
            return False
        return self.expires_at is None or self._clock() < self.expires_at - self._margin

    # ── token requests ───────────────────────────────────────────────────────

    def _form(self, grant: str) -> tuple[dict[str, str], dict[str, str]]:
        s = self.settings
        form = {"grant_type": grant}
        headers: dict[str, str] = {}
        if grant == "password":
            form.update(username=s.username or "", password=s.password or "")
        if grant == "refresh_token":
            form["refresh_token"] = self.refresh_token or ""
        if s.scope:
            form["scope"] = s.scope
        if s.audience:
            form["audience"] = s.audience
        form.update(s.extra)
        if s.client_secret and s.client_auth == "basic":
            raw = f"{s.client_id}:{s.client_secret}".encode()
            headers["Authorization"] = "Basic " + base64.b64encode(raw).decode()
        else:
            form["client_id"] = s.client_id
            if s.client_secret:
                form["client_secret"] = s.client_secret
        return form, headers

    def _request(self, grant: str) -> httpx2.Request:
        form, headers = self._form(grant)
        headers["Accept"] = "application/json"
        return httpx2.Request("POST", self.settings.token_url, data=form, headers=headers)

    def _accept(self, response: httpx2.Response) -> None:
        where = f"OAuth2 token request to {safe_url(self.settings.token_url)}"
        try:
            body = response.json()
        except ValueError:
            body = None
        if not response.is_success or not isinstance(body, dict) or not body.get("access_token"):
            raise OAuth2Error(self._problem(where, response, body))
        self.token = str(body["access_token"])
        kind = str(body.get("token_type") or "Bearer")
        self.token_type = "Bearer" if kind.lower() == "bearer" else kind
        life = body.get("expires_in")
        try:
            self.expires_at = self._clock() + float(life) if life is not None else None
            self._margin = min(self._leeway, float(life) / 2) if life is not None else self._leeway
        except (TypeError, ValueError):
            self.expires_at = None
        if body.get("refresh_token"):
            self.refresh_token = str(body["refresh_token"])

    @staticmethod
    def _problem(where: str, response: httpx2.Response, body: Any) -> str:
        if isinstance(body, dict) and (body.get("error") or body.get("error_description")):
            detail = ": ".join(str(body[k]) for k in ("error", "error_description") if body.get(k))
        else:
            text = response.text
            detail = (redact_json_text(text) or text)[:300] or "no body"
        reason = (
            "answered without an access_token"
            if response.is_success
            else f"failed with {response.status_code}"
        )
        return (
            f"{where} {reason}: {detail}\n"
            "Check token_url, client_id, client_secret, scope and the grant type."
        )

    def _acquire(self) -> Generator[httpx2.Request, httpx2.Response]:
        """Get a token: renew with the refresh token when there is one, else ask again."""
        grant = self.settings.grant_type
        if self.refresh_token and grant in ("password", "refresh_token"):
            try:
                self._accept((yield self._request("refresh_token")))
                return
            except OAuth2Error:
                if grant == "refresh_token":
                    raise
                self.refresh_token = None  # it no longer works; sign in again below
        self._accept((yield self._request(grant)))

    # ── httpx2 hook ──────────────────────────────────────────────────────────

    def _stamp(self, request: httpx2.Request, token: str | None = None) -> None:
        request.headers["Authorization"] = f"{self.token_type} {token or self.token}"

    def _renew(self, stale: str | None) -> Generator[httpx2.Request, httpx2.Response]:
        """Get a new token unless another thread already did while this one waited."""
        with self._lock:
            if self._usable() and self.token != stale:
                return
            yield from self._acquire()

    def auth_flow(self, request: httpx2.Request) -> Generator[httpx2.Request, httpx2.Response]:
        for _ in range(3):  # another thread may clear the token between renewing and reading it
            if not self._usable():
                yield from self._renew(None)
            with self._lock:
                used = self.token
            if used is not None:
                break
        else:
            raise OAuth2Error(
                "OAuth2: no access token could be kept long enough to send a request."
            )
        self._stamp(request, used)
        response = yield request
        if response.status_code == 401 and _replayable(request):
            with self._lock:
                if self.token == used:
                    self.invalidate()
            yield from self._renew(used)
            self._stamp(request)
            yield request

    # ── used by the keywords ─────────────────────────────────────────────────

    def fetch(self, client: httpx2.Client, renew: bool = False) -> str:
        """The current token, getting one first when there is none (or ``renew``)."""
        with self._lock:
            if renew:
                self.invalidate()
            if not self._usable():
                flow = self._acquire()
                request = next(flow)
                while True:
                    response = client.send(request, auth=None)
                    try:
                        request = flow.send(response)
                    except StopIteration:
                        break
            return str(self.token)


def _replayable(request: httpx2.Request) -> bool:
    """The body is in memory (httpx2 read it for this auth), so the request can be sent again."""
    try:
        request.content  # noqa: B018
    except httpx2.RequestNotRead:
        return False
    return True
