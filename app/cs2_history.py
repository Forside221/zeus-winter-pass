"""Client for Valve's CS2 match-history share-code chain.

This endpoint returns the next share code after the known one. It does not return
full per-round statistics or a parsed demo; those are handled by later stages.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

import httpx

ENDPOINT = "https://api.steampowered.com/ICSGOPlayers_730/GetNextMatchSharingCode/v1/"
STEAM_ID_RE = re.compile(r"^7656119\d{10}$")
AUTH_CODE_RE = re.compile(r"^[A-Z0-9]{4}-[A-Z0-9]{5}-[A-Z0-9]{4}$", re.I)
SHARE_CODE_RE = re.compile(r"^CSGO(?:-[A-Z0-9]{5}){5}$", re.I)


class SteamHistoryError(RuntimeError):
    """A safe, user-displayable Steam match-history error."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class NextMatch:
    code: Optional[str]  # None means the supplied knowncode is already current.
    current: bool = False


def validate_inputs(steam_id: str, auth_code: str, known_code: str) -> None:
    if not STEAM_ID_RE.fullmatch(steam_id.strip()):
        raise SteamHistoryError("invalid_steam_id", "Steam profili tasdiqlanmadi.")
    if not AUTH_CODE_RE.fullmatch(auth_code.strip()):
        raise SteamHistoryError("invalid_auth_code", "CS2 match-history kodi noto‘g‘ri.")
    if not SHARE_CODE_RE.fullmatch(known_code.strip()):
        raise SteamHistoryError("invalid_match_token", "Boshlang‘ich match tokeni noto‘g‘ri.")


async def get_next_match_code(
    steam_id: str,
    auth_code: str,
    known_code: str,
    client: Optional[httpx.AsyncClient] = None,
) -> NextMatch:
    """Ask Steam for the match share code immediately after known_code.

    Call repeatedly with each returned code as the new known_code. The caller
    must persist the cursor and deduplicate codes before evaluating rewards.
    Secrets are deliberately excluded from exceptions and logs.
    """
    steam_id = steam_id.strip()
    auth_code = auth_code.strip()
    known_code = known_code.strip()
    validate_inputs(steam_id, auth_code, known_code)

    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=20)
    try:
        response = await http.get(
            ENDPOINT,
            params={
                "steamid": steam_id,
                "steamidkey": auth_code,
                "knowncode": known_code,
            },
        )
    except httpx.TimeoutException as exc:
        raise SteamHistoryError("steam_timeout", "Steam javobi kechikdi. Keyinroq qayta urinib ko‘ring.") from exc
    except httpx.HTTPError as exc:
        raise SteamHistoryError("steam_unavailable", "Steam match-history xizmati hozircha ishlamayapti.") from exc
    finally:
        if owns_client:
            await http.aclose()

    if response.status_code == 202:
        return NextMatch(code=None, current=True)
    if response.status_code == 412:
        raise SteamHistoryError("invalid_match_token", "Match token Steam’da topilmadi; yangi token kiriting.")
    if response.status_code in (403, 401):
        raise SteamHistoryError("invalid_auth_code", "Steam match-history kodi noto‘g‘ri yoki bekor qilingan.")
    if response.status_code in (429, 503):
        raise SteamHistoryError("steam_rate_limited", "Steam vaqtincha ko‘p so‘rov авч байна. Хэсэг хүлээгээд дахин оролдоно уу.")
    if response.status_code != 200:
        raise SteamHistoryError("steam_error", "Steam match-history so‘rovini bajarib bo‘lmadi.")

    try:
        payload = response.json()
        code = payload["result"]["nextcode"]
    except (ValueError, KeyError, TypeError) as exc:
        raise SteamHistoryError("steam_bad_response", "Steam’dan kutilmagan javob keldi.") from exc

    if not isinstance(code, str) or code.lower() in ("n/a", ""):
        return NextMatch(code=None, current=True)
    if not SHARE_CODE_RE.fullmatch(code):
        raise SteamHistoryError("steam_bad_response", "Steam noto‘g‘ri match tokenini qaytardi.")
    return NextMatch(code=code, current=False)
