"""Keeps the keys of your accounts safe.

A key (token) lets anybody post in your name. In the database it is encrypted. The key that
opens it lies somewhere else: in the Credential Manager of Windows, which only your own
Windows user can read. A copy of the database alone is therefore worth nothing.
"""

import json
import logging
import threading
from dataclasses import asdict
from datetime import datetime
from typing import Any

import keyring
from cryptography.fernet import Fernet, InvalidToken
from keyring.errors import KeyringError

from clipforge.core.config import Settings
from clipforge.social.types import SocialError, Tokens, Trouble

logger = logging.getLogger(__name__)

SERVICE = "ClipForge AI"
ENTRY = "key for account tokens"

_creating = threading.Lock()


class Vault:
    def __init__(self, settings: Settings) -> None:
        # Only for computers without a place for keys, such as a server.
        self._given = settings.token_key.get_secret_value()

    def lock(self, tokens: Tokens) -> str:
        """Encrypt. Makes the key when it is needed for the first time."""
        return self.lock_text(json.dumps(asdict(tokens), default=str))

    def lock_text(self, text: str) -> str:
        return Fernet(self._find_key(create=True)).encrypt(text.encode()).decode()

    def open(self, locked: str) -> Tokens:
        values: dict[str, Any] = json.loads(self.open_text(locked))
        for name in ("expires_at", "refresh_expires_at"):
            if values.get(name):
                values[name] = datetime.fromisoformat(values[name])
        return Tokens(**values)

    def open_text(self, locked: str) -> str:
        try:
            return Fernet(self._find_key(create=False)).decrypt(locked.encode()).decode()
        except InvalidToken:
            # The key was deleted or replaced, for example after installing Windows again.
            raise SocialError(
                Trouble.RECONNECT,
                "The saved sign-in cannot be opened on this computer. Connect the account again.",
                code="key_changed",
            ) from None

    def _find_key(self, *, create: bool) -> str:
        if self._given:
            return self._given
        try:
            if key := keyring.get_password(SERVICE, ENTRY):
                return key
            if not create:
                raise SocialError(
                    Trouble.RECONNECT,
                    "The key for your accounts is missing in the Windows Credential Manager. "
                    "Connect the account again.",
                    code="key_missing",
                )
            with _creating:
                if key := keyring.get_password(SERVICE, ENTRY):
                    return key
                keyring.set_password(SERVICE, ENTRY, Fernet.generate_key().decode())
                key = keyring.get_password(SERVICE, ENTRY)
        except KeyringError as error:
            logger.error("No safe place for keys", extra={"reason": type(error).__name__})
            raise SocialError(
                Trouble.SETUP,
                "This computer offers no safe place for keys, so nothing was saved. On Windows "
                "this is the Credential Manager. On a server, set CLIPFORGE_TOKEN_KEY.",
                code="no_keyring",
            ) from None
        if not key:
            raise SocialError(
                Trouble.SETUP, "The Credential Manager did not keep the key.", code="no_keyring"
            )
        logger.info("Made a new key for account tokens")
        return key
