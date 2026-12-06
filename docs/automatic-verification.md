# Automatic participant and prize flow

This document is the target workflow for the fully automated Winter Pass version. The current MVP code still uses manual evidence review; it must not be described as fully automated until the integrations below are implemented and verified.

## Participant onboarding

Collect only:
- iCafe member login/username (account identifier, not its password)
- Steam account verified through Steam OpenID; the application receives the SteamID and profile URL from that sign-in
- FACEIT profile URL / player ID
- CS2 Game Authentication Code and the latest known `CSGO-...` match-sharing code, entered through a private HTTPS connection page
- phone number if required by the published pass rules

Never ask for a Steam password, Steam Guard code, iCafe password, or Steam Web API key from participants. The Steam match-history code is a sensitive read credential: encrypt it at rest, restrict access, allow code rotation only for the same verified SteamID, and never echo it into logs or admin views. Once a participant is linked, keep the SteamID and FACEIT profile bound to that pass; do not expose a participant unlink or account-switch action.

Before activation, verify that the iCafe login resolves to a member in the club's iCafe system and check eligibility (including minimum FACEIT match count). After activation, the pass record must remain bound to the original Telegram participant, SteamID and FACEIT identity. Do not begin level progression until these checks pass.

## Level check button

A participant presses “Tekshirish” for their current level. The server then:
1. Fetches new Valve matchmaking history using the SteamID verified by Steam OpenID, the participant's encrypted Game Authentication Code, and their latest known match-sharing code. The participant does not provide a Steam Web API key.
2. Fetches FACEIT match history and statistics with the club's FACEIT API key.
3. Evaluates the current level's criteria against the relevant match or uninterrupted run of matches.
4. Checks the iCafe session log for the same member login and a club PC session overlapping the match start/end time.
5. Ensures each match has not already been used to complete another level.
6. If every required check passes, atomically records completion and creates the reward credit instruction.
7. Calls the authorized iCafe member-balance API once, records the provider response/idempotency reference, then notifies the participant and unlocks the next level.

If an API is unavailable or returns incomplete/ambiguous data, leave the level uncompleted, explain which check could not be confirmed, and let the participant retry later. A retry must never double-credit the member.

## iCafe session matching

The iCafe integration must expose member identity, PC identifier, session start/end, and an authoritative session record. Match records and iCafe session times must use normalized UTC timestamps. If the iCafe system reports only PC activity without the logged-in member, it cannot prove which participant was present.

## Data and exception handling

- Encrypt CS2 auth codes and API secrets; keep them out of GitHub, Telegram messages, app logs, screenshots and admin tables.
- Keep an audit record of each check: participant, level, match IDs, iCafe session ID, check result, reward request ID and provider response. Never record secret codes.
- Make credit issuance idempotent using a unique reward key per participant and level.
- Retain a small admin panel for integration failures, disputed checks, refunds/reversals, and account-binding exceptions. Ordinary successful levels should require no admin approval.

## Integration gates

Do not enable automatic prize credits until the club confirms:
1. iCafe product/vendor, cafe ID, member lookup and balance-credit API endpoints, and the API credential's permitted operations.
2. A static server IP if the iCafe provider requires an IP allowlist.
3. A club-owned FACEIT API credential and the match/player fields needed to verify each task.
4. How to obtain authoritative FACEIT match details or demos for the tasks. Valve's match-history code must not be treated as proof of a FACEIT match.
5. Whether the required task stats can be derived from the available match records/replays, and which tasks must remain staff-reviewed.
6. The official reward arithmetic. The current rules' displayed total differs from summing its explicit level/milestone line items.
