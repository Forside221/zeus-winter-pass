"""Server-side FACEIT Data API helpers used during participant registration."""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

import httpx

API_BASE = "https://open.faceit.com/data/v4"
PROFILE_HOSTS = {"faceit.com", "www.faceit.com"}


class FaceitError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class FaceitAccount:
    player_id: str
    nickname: str
    steam_id: str
    verified_matches: int


def nickname_from_url(profile_url: str) -> str:
    parsed = urlparse((profile_url or "").strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or not (
        host in PROFILE_HOSTS or host.endswith(".faceit.com")
    ):
        raise FaceitError("invalid_profile", "FACEIT profil havolasi noto‘g‘ri.")
    parts = [unquote(part) for part in parsed.path.split("/") if part]
    if len(parts) >= 3 and len(parts[0]) == 2 and parts[1].lower() == "players":
        parts = parts[1:]
    try:
        index = next(i for i, part in enumerate(parts) if part.lower() == "players")
        nickname = parts[index + 1]
    except (StopIteration, IndexError):
        raise FaceitError("invalid_profile", "FACEIT profil havolasidan nickname topilmadi.")
    if not nickname or len(nickname) > 64 or "/" in nickname:
        raise FaceitError("invalid_profile", "FACEIT profil nickname’i noto‘g‘ri.")
    return nickname


def _api_key(value: str | None = None) -> str:
    key = (value if value is not None else os.getenv("FACEIT_API_KEY", "")).strip()
    if not key:
        raise FaceitError("missing_api_key", "FACEIT tekshiruvi hali sozlanmagan. Klub xodimiga xabar bering.")
    return key


async def _get_json(client: httpx.AsyncClient, path: str, key: str, params=None):
    try:
        response = await client.get(
            API_BASE + path,
            params=params,
            headers={"Authorization": "Bearer " + key, "Accept": "application/json"},
        )
    except httpx.TimeoutException as exc:
        raise FaceitError("timeout", "FACEIT javobi kechikdi. Keyinroq qayta urinib ko‘ring.") from exc
    except httpx.HTTPError as exc:
        raise FaceitError("unavailable", "FACEIT xizmati hozircha ishlamayapti.") from exc
    if response.status_code in (401, 403):
        raise FaceitError("api_key_rejected", "Bot FACEIT ma’lumotlarini ololmadi. Klub xodimiga xabar bering.")
    if response.status_code == 404:
        raise FaceitError("not_found", "FACEIT profili yoki match tarixi topilmadi.")
    if response.status_code == 429:
        raise FaceitError("rate_limited", "FACEIT so‘rovlarni vaqtincha chekladi. Keyinroq urinib ko‘ring.")
    if response.status_code >= 500:
        raise FaceitError("unavailable", "FACEIT xizmati vaqtincha ishlamayapti.")
    if response.status_code != 200:
        raise FaceitError("bad_response", "FACEIT so‘rovini bajarib bo‘lmadi.")
    try:
        return response.json()
    except ValueError as exc:
        raise FaceitError("bad_response", "FACEIT’dan kutilmagan javob keldi.") from exc


async def verify_account(
    profile_url: str,
    steam_id: str,
    api_key: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> FaceitAccount:
    """Resolve a FACEIT profile, bind its CS2-linked SteamID and verify 100 matches."""
    key = _api_key(api_key)
    nickname = nickname_from_url(profile_url)
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=20)
    try:
        player = await _get_json(http, "/players", key, {"nickname": nickname, "game": "cs2"})
        if not isinstance(player, dict):
            raise FaceitError("bad_profile", "FACEIT profili kutilmagan formatda qaytdi.")
        player_id = player.get("player_id")
        if not isinstance(player_id, str) or not player_id:
            raise FaceitError("bad_profile", "FACEIT profilidan player ID olinmadi.")
        games = player.get("games") or {}
        game = games.get("cs2") or {}
        linked_steam_id = str(game.get("game_player_id") or "").strip()
        if not linked_steam_id:
            raise FaceitError("steam_not_linked", "FACEIT profilida Steam akkaunti bog‘lanmagan.")
        if steam_id and linked_steam_id != steam_id:
            raise FaceitError("account_mismatch", "FACEIT va Steam profillari bir-biriga mos emas.")

        seen = set()
        count = 0
        offset = 0
        while offset <= 900 and count < 100:
            history = await _get_json(
                http,
                f"/players/{player_id}/history",
                key,
                {
                    "game": "cs2",
                    "from": 0,
                    "to": int(time.time()),
                    "offset": offset,
                    "limit": 100,
                },
            )
            items = history.get("items") if isinstance(history, dict) else None
            if not isinstance(items, list):
                raise FaceitError("bad_history", "FACEIT match tarixi kutilgan formatda emas.")
            if not items:
                break
            for item in items:
                if not isinstance(item, dict) or not isinstance(item.get("match_id"), str) or not item["match_id"]:
                    raise FaceitError("bad_history", "FACEIT o‘yinlar ro‘yxatini to‘liq qaytarmadi.")
                seen.add(item["match_id"])
            count = len(seen)
            offset += len(items)
        if count < 100:
            raise FaceitError("not_enough_matches", "FACEIT’da kamida 100 ta match bo‘lishi kerak.")
        return FaceitAccount(
            player_id=player_id,
            nickname=str(player.get("nickname") or nickname),
            steam_id=linked_steam_id,
            verified_matches=count,
        )
    finally:
        if owns_client:
            await http.aclose()
