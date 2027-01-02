"""Evaluate unambiguous FACEIT CS2 statistics for the linked player."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

import httpx

from app.faceit_client import FaceitError, _get_json

# Number of qualifying matches, consecutive requirement, minimum stats per match.
RULES = {
    1: (1, False, {"Result": 0}),
    2: (2, False, {"Result": 0}),
    8: (3, False, {"Result": 1}),
    17: (3, True, {"Result": 1}),
    26: (4, True, {"Result": 1}),
    3: (2, False, {"Result": 1}),
    4: (1, False, {"Kills": 20}),
    5: (1, False, {"Headshots": 12}),
    6: (1, False, {"Bomb objectives": 8}),
    7: (1, False, {"MVPs": 4}),
    9: (1, False, {"Triple Kills": 2}),
    10: (1, False, {"K/D Ratio": 1.4}),
    11: (1, False, {"Assists": 10}),
    12: (2, True, {"Result": 1}),
    13: (1, False, {"ADR": 95}),
    14: (1, False, {"1v2Wins": 1}),
    15: (1, False, {"Kills": 25}),
    16: (1, False, {"Quadro Kills": 1}),
    18: (1, False, {"K/D Ratio": 1.6, "Result": 1}),
    19: (1, False, {"Headshots %": 55, "Kills": 18}),
    20: (1, False, {"Clutches won": 3}),
    21: (3, True, {"Result": 1}),
    22: (1, False, {"Clutches won": 2}),
    23: (1, False, {"ADR": 100}),
    24: (1, False, {"Kills": 30}),
    25: (1, False, {"1v3Wins": 1}),
    27: (1, False, {"K/D Ratio": 1.8, "Result": 1}),
    28: (2, False, {"Quadro Kills": 1}),
    29: (4, True, {"Result": 1}),
    30: (1, False, {"Penta Kills": 1}),
    31: (1, False, {"ADR": 110, "Result": 1}),
    33: (1, False, {"Kills": 30}),
    34: (5, False, {"Result": 1}),
    35: (1, False, {"Quadro Kills": 1, "Result": 1}),
    36: (3, True, {"K/D Ratio": 1.35}),
    37: (1, False, {"Headshots %": 65, "Kills": 18}),
    39: (1, False, {"Top two in decisive win": 1}),
    41: (1, False, {"ADR": 120, "Result": 1}),
    42: (4, True, {"ADR": 95}),
    43: (1, False, {"K/D Ratio": 2, "Kills": 22, "Result": 1}),
    44: (8, False, {"Result": 1}),
    45: (1, False, {"K/D Ratio": 1.8, "ADR": 105, "Kills": 25, "Result": 1}),
}
TOTALS = {32: (100, ("Kills",)), 38: (8, ("Triple Kills", "Quadro Kills", "Penta Kills")), 40: (150, ("Kills",))}


def number(stats, key):
    # Missing categories contribute zero towards a minimum, never a fabricated win.
    component_keys = {
        "Bomb objectives": ("Bomb planted", "Bomb defused"),
        "Clutches won": ("1v1Wins", "1v2Wins", "1v3Wins", "1v4Wins", "1v5Wins"),
    }
    if key in component_keys:
        values = [number(stats, component) for component in component_keys[key]]
        return sum(value for value in values if value is not None) if any(value is not None for value in values) else None
    try:
        value = Decimal(str(stats[key]))
        if value.is_finite() and value >= 0:
            return value
    except (KeyError, InvalidOperation, TypeError):
        pass
    return None


def evaluate(level, matches):
    selected = []
    total = 0
    for mid, stats in matches:
        if level in TOTALS:
            target, keys = TOTALS[level]
            values = [number(stats, key) for key in keys]
            contribution = sum(v for v in values if v is not None)
            if contribution:
                selected.append(mid)
                total += contribution
            if total >= target:
                return selected
        else:
            count, consecutive, thresholds = RULES[level]
            if all((v := number(stats, k)) is not None and v >= Decimal(str(limit))
                   for k, limit in thresholds.items()):
                selected.append(mid)
                if len(selected) == count:
                    return selected
            elif consecutive:
                selected.clear()
    return []


def decisive_win(scorecard, player_id):
    """Require a single map, a win by at least seven rounds and a top-two kill count."""
    rounds = scorecard.get("rounds") if isinstance(scorecard, dict) else None
    if not isinstance(rounds, list) or len(rounds) != 1 or not isinstance(rounds[0], dict):
        return False
    teams = rounds[0].get("teams")
    if not isinstance(teams, list) or len(teams) != 2 or not all(isinstance(team,dict) for team in teams):
        return False
    for team, opponent in (teams, reversed(teams)):
        players = team.get("players")
        if not isinstance(players,list) or len(players)<2 or not all(isinstance(p,dict) for p in players):
            continue
        kills = {p.get("player_id"): number(p.get("player_stats"), "Kills") for p in players}
        if player_id not in kills or None in kills or len(kills)!=len(players) or None in kills.values():
            continue
        own = number(team.get("team_stats"), "Final Score")
        other = number(opponent.get("team_stats"), "Final Score")
        return (own is not None and other is not None and own >= 13 and own-other >= 7
                and sum(k>kills[player_id] for k in kills.values())<2)
    return False


async def eligible_matches(player_id, since, api_key, used, level=None):
    """Join match history (seconds) to player statistics (milliseconds).
    Keep missing and already-used games as streak breakers.
    """
    start = datetime.fromisoformat(since).timestamp()
    now = datetime.now(timezone.utc).timestamp()
    async with httpx.AsyncClient(timeout=15) as http:
        async def pages(path, params, max_offset):
            rows = []
            for offset in range(0, max_offset + 1, 100):
                data = await _get_json(http, path, api_key, dict(params, offset=offset, limit=100))
                items = data.get("items") if isinstance(data, dict) else None
                if not isinstance(items, list) or any(not isinstance(r, dict) for r in items):
                    raise FaceitError("bad_history", "FACEIT to‘liq ma’lumot bermadi. Keyinroq qayta tekshiring.")
                rows.extend(items)
                if len(items) < 100:
                    break
            else:
                raise FaceitError("history_incomplete", "FACEIT tarixi juda katta. Tekshiruv uchun to‘liq ma’lumot olinmadi.")
            return rows

        path = f"/players/{player_id}"
        history = await pages(path + "/history", {"game": "cs2", "from": int(start), "to": int(now)}, 1000)
        if not history:
            return []
        stats = await pages(path + "/games/cs2/stats", {"from": int(start * 1000), "to": int(now * 1000)}, 200)
        by_id = {}
        for row in stats:
            values = row.get("stats")
            if isinstance(values, dict) and isinstance(values.get("Match Id"), str):
                mid = values["Match Id"]
                # Ambiguous multi-map rows cannot establish a single match statistic.
                by_id[mid] = {} if mid in by_id else values
        chronology = {}
        for row in history:
            mid, began, finished = row.get("match_id"), row.get("started_at"), row.get("finished_at")
            if not isinstance(mid, str) or not isinstance(began, (int, float)) or not isinstance(finished, (int, float)):
                raise FaceitError("bad_history", "FACEIT o‘yin vaqtini tasdiqlamadi. Keyinroq qayta tekshiring.")
            if start <= began <= finished <= now:
                chronology[mid] = began
        if level == 39:
            # Inspect qualifying wins; never ask the participant to submit evidence.
            wins = [mid for mid in sorted(chronology, key=chronology.get, reverse=True)
                    if mid not in used and number(by_id.get(mid, {}), "Result")==1]
            for mid in wins:
                card = await _get_json(http, f"/matches/{mid}/stats", api_key)
                if decisive_win(card, player_id):
                    by_id[mid] = {"Top two in decisive win": 1}
                    break
        return [(mid, {} if mid in used else by_id.get(mid, {}))
                for mid in sorted(chronology, key=lambda mid: (chronology[mid], mid))]
