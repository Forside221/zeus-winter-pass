# CS2 automatic results integration — remaining dependency

Status: client adapter implemented and tested with fixtures. No live details provider is included or configured. This is a release blocker for Premier verification.

## What is needed

Run a club-operated service which obtains historical match details using Valve's Game Coordinator and, where required, parses replays. It needs a supported Steam client session, reconnect handling, durable cache, CS2 mode detection proven with real Premier/Competitive/Wingman samples, player/team mapping and full match statistics. A dedicated club Steam account is the proposed option. No participant Steam login is needed. Credentials must be installed directly on the service host, never committed or pasted into chat.

The existing `STEAM_WEB_API_KEY` in Render stays in place. It is not the details-service credential. `CS2_DETAILS_URL` and `CS2_DETAILS_TOKEN` are only set after this additional service actually exists. Do not put an arbitrary URL or the Steam Web API key in these fields.

## Private server contract

The bot POSTs to `{CS2_DETAILS_URL}/match` over HTTPS, with `Authorization: Bearer <CS2_DETAILS_TOKEN>` and JSON `{ "share_code": "CSGO-...", "steam_id": "7656119..." }`. The provider must authenticate requests and fetch/validate the player and match directly from Valve data; it must not trust participant supplied results. It must not log tokens, auth codes or share codes.

A successful JSON response must include:

- `share_code`: exact requested code.
- `steam_id`: exact requested player, verified present in the match.
- `match_id`: canonical numeric match ID as a string.
- `complete`: boolean true only for a verified final result.
- `mode`: `premier`, `competitive`, or `wingman`, established from reliable source data, not inferred merely from 5v5 or a score.
- `started_at`, `finished_at`: Unix seconds. The start must represent actual match start, and the result must be final.
- `stats`: numeric values using the rule names in `app/level_checks.py`. `Result` must be integer 1 for a player win, 0 for a loss or draw. Required generic stats include Kills, Headshots, Assists, MVPs, Bomb planted, Bomb defused, clutch wins and Headshots %. Missing stats must be omitted, never guessed.

Return HTTP 202 or 503 while details are unavailable. Never return a fake final result. The client will keep the unresolved cursor and retry. Only completely validated responses advance the cursor; already fetched records are cached in SQLite. Incomplete history prevents level completion. Used match IDs cannot earn another reward. Counts/streaks only consider games starting after the current level opens.

## Required live acceptance checks before launch

1. Verify mode detection on actual Premier, Competitive and Wingman matches.
2. Verify win/loss/draw, overtime and team changes against real replay results.
3. Verify the requested player's identity and match start/end times.
4. Check missing/expired replays, rate limits, reconnect and delayed results without granting rewards.
5. Check FACEIT field availability for every task, especially bomb objectives, MVPs and clutches. Implement a trusted demo-statistics source for any missing categories.
6. Run a real participant through registration and both source checks; prove the deployment uses durable database storage.

The API/provider work is not complete merely because the adapter unit tests pass.
