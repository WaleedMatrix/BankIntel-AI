"""Local session authority for one operator-controlled synthetic workspace."""

import secrets
from collections import deque
from hashlib import sha256
from time import monotonic
from typing import Annotated, Literal

from fastapi import HTTPException, Request
from pydantic import Field, StringConstraints

from bankintel.core.config import Settings
from bankintel.documents.identity import Contract
from bankintel.orchestration.service import TrustedPrincipal

COOKIE = "bankintel_session"
SESSION_SECONDS = 3600
Role = Literal["analyst", "reviewer"]


class SignIn(Contract):
    username: Role
    passphrase: Annotated[str, StringConstraints(min_length=1, max_length=256)] = Field(repr=False)


class Identity(Contract):
    username: Role
    reviewer: bool


def fingerprint(value: str) -> bytes:
    return sha256(value.encode()).digest()


class SessionAuthority:
    def __init__(self, config: Settings) -> None:
        analyst, reviewer = config.live_analyst_secret, config.live_reviewer_secret
        assert analyst is not None and reviewer is not None
        self._hashes = {
            "analyst": fingerprint(analyst.get_secret_value()),
            "reviewer": fingerprint(reviewer.get_secret_value()),
        }
        self._sessions: dict[bytes, tuple[Role, float]] = {}
        self._failed: deque[float] = deque()
        self.origin = config.live_origin

    def require_origin(self, request: Request) -> None:
        if request.headers.get("origin") != self.origin:
            raise HTTPException(403, "request_origin_denied")

    def sign_in(self, form: SignIn) -> str:
        now = monotonic()
        self._sessions = {key: value for key, value in self._sessions.items() if value[1] > now}
        while self._failed and self._failed[0] + 60 <= now:
            self._failed.popleft()
        if len(self._failed) >= 12:
            raise HTTPException(429, "sign_in_limited")
        if not secrets.compare_digest(fingerprint(form.passphrase), self._hashes[form.username]):
            self._failed.append(now)
            raise HTTPException(401, "sign_in_required")
        if len(self._sessions) >= 32:
            raise HTTPException(503, "session_capacity")
        token = secrets.token_urlsafe(32)
        self._sessions[fingerprint(token)] = (form.username, now + SESSION_SECONDS)
        return token

    def identity(self, request: Request) -> Identity:
        value = request.cookies.get(COOKIE, "")
        entry = self._sessions.get(fingerprint(value))
        if entry is None or entry[1] <= monotonic():
            raise HTTPException(401, "sign_in_required")
        return Identity(username=entry[0], reviewer=entry[0] == "reviewer")

    def sign_out(self, request: Request) -> None:
        self._sessions.pop(fingerprint(request.cookies.get(COOKIE, "")), None)


def principal(identity: Identity) -> TrustedPrincipal:
    return TrustedPrincipal(identity.username, "local-synthetic", human=identity.reviewer)
