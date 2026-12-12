"""Kennwortprüfung mit Sperre nach Fehlversuchen (serverseitig)."""
from __future__ import annotations

import hashlib
import hmac
import math
import secrets
import time
from collections.abc import Callable

from homeassistant.core import HomeAssistant

PBKDF2_ITERATIONS = 120_000
MAX_PASSWORD_LENGTH = 256
MAX_FAILS = 5  # Fehlversuche ...
FAIL_WINDOW_S = 300  # ... innerhalb von 5 Minuten ...
LOCK_S = 300  # ... führen zu 5 Minuten Sperre


class PasswordError(Exception):
    """Kennwort fehlt, ist falsch, oder die Person ist gesperrt."""


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt_hex, digest_hex = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations))
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


class PasswordGate:
    """Prüft Kennwörter. Fehlversuche werden je Benutzer gezählt."""

    def __init__(self, hass: HomeAssistant, get_hash: Callable[[], str]) -> None:
        self._hass = hass
        self._get_hash = get_hash
        self._fails: dict[str, list[float]] = {}
        self._locked_until: dict[str, float] = {}

    async def async_check(self, password: str | None, who: str | None) -> None:
        """Wirft PasswordError, wenn das Kennwort nicht stimmt."""
        key = who or "anonym"
        now = time.monotonic()
        until = self._locked_until.get(key, 0.0)
        if until > now:
            minutes = max(1, math.ceil((until - now) / 60))
            raise PasswordError(f"Zu viele Fehlversuche. Bitte in {minutes} Minute(n) erneut versuchen.")
        if not password:
            raise PasswordError("Kennwort erforderlich.")
        ok = len(password) <= MAX_PASSWORD_LENGTH and await self._hass.async_add_executor_job(
            verify_password, password, self._get_hash()
        )
        if ok:
            self._fails.pop(key, None)
            return
        recent = [t for t in self._fails.get(key, []) if now - t < FAIL_WINDOW_S] + [now]
        if len(recent) >= MAX_FAILS:
            self._fails.pop(key, None)
            self._locked_until[key] = now + LOCK_S
            raise PasswordError("Zu viele Fehlversuche. Für 5 Minuten gesperrt.")
        self._fails[key] = recent
        raise PasswordError("Falsches Kennwort.")
