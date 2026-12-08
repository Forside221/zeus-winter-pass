"""Validation and authenticated encryption for participant Steam credentials."""
from __future__ import annotations

import os
import re

from cryptography.fernet import Fernet, InvalidToken

AUTH_CODE_RE = re.compile(r"^[A-Z0-9]{4}-[A-Z0-9]{5}-[A-Z0-9]{4}$", re.I)
MATCH_CODE_RE = re.compile(r"^CSGO(?:-[A-Z0-9]{5}){5}$", re.I)


class SecretConfigurationError(RuntimeError):
    pass


def normalize_auth_code(value: str) -> str:
    value = (value or "").strip()
    if not AUTH_CODE_RE.fullmatch(value):
        raise ValueError("Steam ruxsat kodini XXXX-XXXXX-XXXX shaklida kiriting.")
    return value


def normalize_match_code(value: str) -> str:
    value = (value or "").strip()
    if not MATCH_CODE_RE.fullmatch(value):
        raise ValueError("O‘yin kodini CSGO- bilan birga Steam sahifasidan to‘liq nusxalang.")
    return value


def _fernet() -> Fernet:
    key = os.getenv("FERNET_KEY", "").strip()
    if not key:
        raise SecretConfigurationError("FERNET_KEY sozlanmagan.")
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise SecretConfigurationError("FERNET_KEY noto‘g‘ri formatda.") from exc


def encrypt_auth_code(value: str) -> str:
    normalized = normalize_auth_code(value)
    return _fernet().encrypt(normalized.encode("ascii")).decode("ascii")


def decrypt_auth_code(ciphertext: str) -> str:
    try:
        return _fernet().decrypt(ciphertext.encode("ascii")).decode("ascii")
    except (InvalidToken, ValueError, UnicodeEncodeError) as exc:
        raise SecretConfigurationError("Saqlangan Steam kodi ochilmadi.") from exc
