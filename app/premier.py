"""Automatic Valve match-code sync and trusted match-details adapter.

A Web API share code is not proof of Premier mode or a win. The separately
operated details provider must obtain those facts from Valve GC/demo data.
No participant-submitted statistics or administrator approvals are accepted.
"""
import json
import os
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx

from app.cs2_history import get_next_match_code, SteamHistoryError
from app.steam_secrets import decrypt_auth_code

PREMIER_LEVELS = {2, 8, 17, 26}
GENERIC_LEVELS = {4, 5, 6, 7, 11, 19, 20}


def premier_configured():
    url = urlparse(os.getenv('CS2_DETAILS_URL', ''))
    return bool(url.scheme == 'https' and url.hostname and not url.username and
                not url.query and not url.fragment and os.getenv('CS2_DETAILS_TOKEN', '').strip())


def failure(code='details_unavailable'):
    return SteamHistoryError(code, 'Steam o‘yin natijalari hozircha olinmadi. Darajangiz saqlangan. Keyinroq /check bilan qayta tekshiring.')


def validate_details(data, share, steam_id):
    if not isinstance(data, dict) or data.get('share_code') != share or data.get('steam_id') != steam_id:
        raise failure('details_mismatch')
    if data.get('complete') is not True:
        raise failure('details_pending')
    mid = data.get('match_id')
    if not isinstance(mid, str) or not mid.isdecimal() or len(mid) > 20:
        raise failure('details_invalid')
    if data.get('mode') not in ('premier','competitive','wingman'):
        raise failure('details_mode_unknown')
    began, ended = data.get('started_at'), data.get('finished_at')
    if (type(began) not in (int,float) or type(ended) not in (int,float) or
            not 0 < began <= ended <= datetime.now(timezone.utc).timestamp()):
        raise failure('details_time_invalid')
    stats = data.get('stats')
    if not isinstance(stats,dict) or type(stats.get('Result')) is not int or stats['Result'] not in (0,1):
        raise failure('details_result_missing')
    # A completed loss/draw still counts as a played game, and breaks win streaks.
    stats = dict(stats, Completed=1)
    return dict(data, stats=stats)


async def premier_matches(c, person, since, used, premier_only=True):
    if not premier_configured():
        raise failure('details_not_configured')
    if not person['steam_id'] or not person['steam_auth_encrypted'] or not person['match_cursor']:
        raise SteamHistoryError('missing_codes','Steam match-history kodlarini /connectsteam orqali ulang.')
    c.execute('''CREATE TABLE IF NOT EXISTS valve_matches(
        person INTEGER NOT NULL REFERENCES people(id),share_code TEXT NOT NULL,
        payload TEXT NOT NULL,PRIMARY KEY(person,share_code))''')
    cursor = person['match_cursor']
    auth = decrypt_auth_code(person['steam_auth_encrypted'])
    seen = {cursor}
    async with httpx.AsyncClient(timeout=20) as http:
        for _ in range(10):
            nxt = await get_next_match_code(person['steam_id'],auth,cursor,http)
            if nxt.current:
                break
            if not nxt.code or nxt.code in seen:
                raise failure('history_cycle')
            try:
                response = await http.post(os.environ['CS2_DETAILS_URL'].rstrip('/')+'/match',
                    headers={'Authorization':'Bearer '+os.environ['CS2_DETAILS_TOKEN']},
                    json={'share_code':nxt.code,'steam_id':person['steam_id']})
                response.raise_for_status()
                data = validate_details(response.json(),nxt.code,person['steam_id'])
            except (httpx.HTTPError,ValueError,TypeError):
                raise failure() from None
            c.execute('INSERT OR REPLACE INTO valve_matches VALUES(?,?,?)',
                      (person['id'],nxt.code,json.dumps(data)))
            seen.add(nxt.code)
            cursor = nxt.code
            c.execute('UPDATE people SET match_cursor=? WHERE id=?',(cursor,person['id']))
        else:
            # Save synchronization progress, but never decide a streak from a truncated history.
            raise SteamHistoryError('history_backlog','Steam tarixi yangilanmoqda. /check tugmasini yana bosing.')
    start = datetime.fromisoformat(since).timestamp()
    games = {}
    for row in c.execute('SELECT payload FROM valve_matches WHERE person=?',(person['id'],)):
        data = json.loads(row[0])
        modes = ('premier',) if premier_only else ('premier','competitive')
        if data['started_at'] >= start and data['mode'] in modes:
            mid = 'steam:'+data['match_id']
            item = (data['started_at'],mid,{} if mid in used else data['stats'])
            if mid in games and games[mid] != item:
                raise failure('conflicting_match')
            games[mid] = item
    return [(mid,stats) for _,mid,stats in sorted(games.values(),key=lambda x:(x[0],x[1]))]
