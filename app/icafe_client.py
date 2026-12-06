"""Server-side iCafe API client for the proposed Zeus integration contract."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

import httpx


class ICafeError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ICafeMember:
    member_id: str
    login: str
    club_id: str
    status: str


@dataclass(frozen=True)
class ICafeSession:
    session_id: str
    member_id: str
    pc_id: str
    started_at: datetime
    ended_at: datetime


@dataclass(frozen=True)
class ICafeCredit:
    transaction_id: str
    balance_uzs: int


def _config(base_url: str | None = None, api_key: str | None = None, club_id: str | None = None):
    base = (base_url if base_url is not None else os.getenv("ICAFE_API_BASE_URL", "")).strip().rstrip("/")
    key = (api_key if api_key is not None else os.getenv("ICAFE_API_KEY", "")).strip()
    club = (club_id if club_id is not None else os.getenv("ICAFE_CLUB_ID", "")).strip()
    if not base or not key or not club:
        raise ICafeError("not_configured", "iCafe API serverda sozlanmagan.")
    return base, key, club


def _timestamp(value: Any) -> datetime:
    if not isinstance(value, str) or not value:
        raise ICafeError("bad_response", "iCafe sessiya vaqti noto‘g‘ri.")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ICafeError("bad_response", "iCafe sessiya vaqti noto‘g‘ri.") from exc
    if result.tzinfo is None:
        raise ICafeError("bad_response", "iCafe sessiya vaqti UTC timezone bilan bo‘lishi kerak.")
    return result.astimezone(timezone.utc)


class ICafeClient:
    """Client for the server-to-server API contract documented in docs/automatic-verification.md."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        club_id: str | None = None,
        client: httpx.AsyncClient | None = None,
    ):
        self.base_url, self.api_key, self.club_id = _config(base_url, api_key, club_id)
        self._client = client
        self._owns_client = client is None

    async def __aenter__(self):
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=20)
        return self

    async def __aexit__(self, exc_type, exc, tb):
        if self._owns_client and self._client is not None:
            await self._client.aclose()

    async def _get_json(self, method: str, path: str, *, params=None, json_body=None, idempotency_key=None):
        if self._client is None:
            raise RuntimeError("Use ICafeClient as an async context manager.")
        headers = {
            "Authorization": "Bearer " + self.api_key,
            "Accept": "application/json",
        }
        if json_body is not None:
            headers["Content-Type"] = "application/json"
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        try:
            response = await self._client.request(
                method,
                self.base_url + path,
                params=params,
                json=json_body,
                headers=headers,
            )
        except httpx.TimeoutException as exc:
            raise ICafeError("timeout", "iCafe API javobi kechikdi. Keyinroq qayta urinib ko‘ring.") from exc
        except httpx.HTTPError as exc:
            raise ICafeError("unavailable", "iCafe API hozircha ishlamayapti.") from exc
        if response.status_code == 401 or response.status_code == 403:
            raise ICafeError("credentials_rejected", "iCafe API kaliti yoki ruxsati noto‘g‘ri.")
        if response.status_code == 404:
            raise ICafeError("not_found", "iCafe a’zosi yoki ma’lumoti topilmadi.")
        if response.status_code == 409:
            raise ICafeError("conflict", "iCafe so‘rovi bilan bog‘liq ziddiyat aniqlandi.")
        if response.status_code == 429:
            raise ICafeError("rate_limited", "iCafe API vaqtincha so‘rovlarni chekladi.")
        if response.status_code >= 500:
            raise ICafeError("unavailable", "iCafe API vaqtincha ishlamayapti.")
        if response.status_code not in (200, 201):
            raise ICafeError("bad_response", "iCafe API so‘rovini bajarib bo‘lmadi.")
        try:
            payload = response.json()
        except ValueError as exc:
            raise ICafeError("bad_response", "iCafe API’dan kutilmagan javob keldi.") from exc
        if not isinstance(payload, dict):
            raise ICafeError("bad_response", "iCafe API’dan kutilmagan javob keldi.")
        return payload

    async def resolve_member(self, login: str) -> ICafeMember:
        payload = await self._get_json(
            "GET",
            f"/v1/clubs/{quote(self.club_id, safe='')}/members/resolve",
            params={"login": login},
        )
        member_id = payload.get("member_id")
        returned_login = payload.get("login")
        returned_club = str(payload.get("club_id") or "")
        status = str(payload.get("status") or "").lower()
        if not isinstance(member_id, str) or not member_id or not isinstance(returned_login, str):
            raise ICafeError("bad_response", "iCafe a’zo javobida kerakli maydonlar yo‘q.")
        if returned_login.casefold() != login.casefold() or returned_club != self.club_id:
            raise ICafeError("member_mismatch", "iCafe akkaunti yoki klub ID mos kelmadi.")
        if status not in ("active", "enabled"):
            raise ICafeError("member_inactive", "iCafe akkaunti faol emas.")
        return ICafeMember(member_id, returned_login, returned_club, status)

    async def get_balance(self, member_id: str) -> int:
        payload = await self._get_json("GET", f"/v1/members/{quote(member_id, safe='')}/balance")
        try:
            amount = int(payload["balance_uzs"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ICafeError("bad_response", "iCafe balans javobi noto‘g‘ri.") from exc
        if amount < 0:
            raise ICafeError("bad_response", "iCafe balans javobi manfiy qiymat qaytardi.")
        return amount

    async def get_sessions(self, member_id: str, start: datetime, end: datetime) -> list[ICafeSession]:
        if start.tzinfo is None or end.tzinfo is None or end <= start:
            raise ValueError("Session query requires an increasing timezone-aware interval.")
        payload = await self._get_json(
            "GET",
            f"/v1/members/{quote(member_id, safe='')}/sessions",
            params={
                "from": start.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
                "to": end.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            },
        )
        rows = payload.get("sessions")
        if not isinstance(rows, list):
            raise ICafeError("bad_response", "iCafe sessiya javobi noto‘g‘ri.")
        result = []
        for row in rows:
            if not isinstance(row, dict):
                raise ICafeError("bad_response", "iCafe sessiya javobi noto‘g‘ri.")
            fields = [row.get("session_id"), row.get("member_id"), row.get("pc_id")]
            if not all(isinstance(v, str) and v for v in fields):
                raise ICafeError("bad_response", "iCafe sessiya javobida kerakli maydonlar yo‘q.")
            if fields[1] != member_id:
                raise ICafeError("member_mismatch", "iCafe sessiyasi boshqa a’zoga tegishli.")
            result.append(ICafeSession(fields[0], fields[1], fields[2], _timestamp(row.get("started_at")), _timestamp(row.get("ended_at"))))
        return result

    async def credit(self, member_id: str, amount_uzs: int, reference: str, reason: str) -> ICafeCredit:
        if amount_uzs <= 0 or not reference or not reason:
            raise ValueError("Credit amount, reference and reason are required.")
        payload = await self._get_json(
            "POST",
            f"/v1/members/{quote(member_id, safe='')}/credits",
            json_body={
                "amount_uzs": amount_uzs,
                "reference": reference,
                "reason": reason,
            },
            idempotency_key=reference,
        )
        transaction_id = payload.get("transaction_id")
        try:
            balance = int(payload["balance_uzs"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ICafeError("bad_response", "iCafe bonus javobi noto‘g‘ri.") from exc
        if not isinstance(transaction_id, str) or not transaction_id:
            raise ICafeError("bad_response", "iCafe tranzaksiya ID’si qaytmadi.")
        return ICafeCredit(transaction_id, balance)

