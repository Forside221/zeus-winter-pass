# Automatic participant and prize flow

## Current implementation

The current app checks a participant's FACEIT profile and CS2 match count during registration with the club's server-side FACEIT Data API key. It later verifies Steam ownership through Steam OpenID and requires the SteamID to match the Steam account linked to that FACEIT profile. The profile and Steam account are then locked to the pass.

Level-specific evidence is still reviewed by an administrator. iCafe sessions are not queried, and reward credits are manually issued in the iCafe system and marked as paid in the panel. Do not describe the current version as fully automated.

## Participant onboarding

Collect only:
- iCafe member login/username (account identifier, not its password)
- FACEIT profile URL; resolve the player ID, CS2-linked Steam ID and minimum match count through the club's server-side FACEIT API key
- Steam account verified through Steam OpenID; compare the returned SteamID with the Steam ID linked in FACEIT
- CS2 Game Authentication Code and the latest known `CSGO-...` match-sharing code, entered through a private HTTPS connection page
- phone number if required by the published pass rules

Never ask for a Steam password, Steam Guard code, iCafe password, or a Steam Web API key from participants. The Steam match-history code is a sensitive read credential: encrypt it at rest, restrict access, allow code rotation only for the same verified SteamID, and never echo it into logs or admin views. Once a participant is approved, keep the SteamID and FACEIT profile bound to that pass; do not expose a participant unlink or account-switch action.

The iCafe login is collected for staff review only until the club's provider API is integrated.

## Target level check

A future “Tekshirish” action should:
1. Fetch new Valve matchmaking history using the SteamID verified by Steam OpenID, the participant's encrypted Game Authentication Code, and their latest known match-sharing code. The participant does not provide a Steam Web API key.
2. Fetch FACEIT match history and statistics with the club's FACEIT API key.
3. Evaluate the current level's criteria against the relevant match or uninterrupted run of matches.
4. Check the iCafe session log for the same member login and a club PC session overlapping the match start/end time.
5. Ensure each match has not already been used to complete another level.
6. If every required check passes, atomically record completion and create the reward credit instruction.
7. Call the authorized iCafe member-balance API once, record the provider response/idempotency reference, then notify the participant and unlock the next level.

If an API is unavailable or returns incomplete/ambiguous data, leave the level uncompleted, explain which check could not be confirmed, and let the participant retry later. A retry must never double-credit the member.

## iCafe session matching

The iCafe integration must expose member identity, PC identifier, session start/end, and an authoritative session record. Match records and iCafe session times must use normalized UTC timestamps. If the iCafe system reports only PC activity without the logged-in member, it cannot prove which participant was present.

## Data and exception handling

- Encrypt CS2 auth codes and API secrets; keep them out of GitHub, Telegram messages, app logs, screenshots and admin tables.
- Keep an audit record of each check: participant, level, match IDs, iCafe session ID, check result, reward request ID and provider response. Never record secret codes.
- Make credit issuance idempotent using a unique reward key per participant and level.
- Keep an admin panel for integration failures, disputed checks, refunds/reversals, and account-binding exceptions. Ordinary successful levels should require no admin approval.

## Integration gates

Do not enable automatic prize credits until the club confirms:
1. iCafe product/vendor, club ID, member lookup, session-history and balance-credit API endpoints, and credential permissions.
2. A static server IP if the iCafe provider requires an IP allowlist.
3. A club-owned FACEIT API credential and the match/player fields needed to verify each task.
4. How to obtain authoritative FACEIT match details or demos for each task. Valve's match-history code must not be treated as proof of a FACEIT match.
5. Whether the required task stats can be derived from the available match records/replays, and which tasks must remain staff-reviewed.
6. The official reward arithmetic. The current rules' displayed total differs from summing its explicit level/milestone line items.
