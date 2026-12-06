# Zeus Winter Pass

Telegram bot and administrator web panel for the Zeus Gaming Club 2026–2027 CS2 pass.

## Current implementation

The Telegram registration, secure Steam OpenID connection and FACEIT eligibility check are implemented. Registration can auto-activate after the iCafe member, FACEIT account and linked Steam account pass checks, provided the iCafe API follows the contract in [automatic-verification.md](docs/automatic-verification.md). The app is **not yet fully automated**: level checks, iCafe session matching and automatic balance credits are not connected to the bot flow yet.

## Deploy on Render

The repository includes two Render Blueprint files. `render.yaml` configures the paid production service in Frankfurt with a persistent disk at `/data`; `render-free.yaml` is for a no-cost trial without persistent storage. Choose the corresponding Blueprint file when creating the Render Blueprint. Both use Render's HTTPS URL for Steam OpenID. Connect Render to the private GitHub repository. Enter the Telegram bot token and a generated Fernet key when prompted; add `FACEIT_API_KEY` and the three `ICAFE_API_*` values in the service Environment settings when available. The app can start without the latter values, but registration will stop at iCafe until its API is provided.

For the free trial, UptimeRobot's five-minute HTTP check may delay Render's idle sleep, but it cannot guarantee uninterrupted uptime or preserve SQLite data. Render's Free web services sleep after 15 minutes without inbound requests, and their local file system is ephemeral. Use the paid compute plan and attached disk in `render.yaml` before storing real participant records.

## Configure and run

Requirements: Docker Engine with the Docker Compose plugin, a Telegram bot token from BotFather, a FACEIT Data API server-side key, the iCafe provider API credentials, a public HTTPS domain for Steam linking, and a generated Fernet key.

1. Clone this private repository on the server.
2. Copy `.env.example` to `.env`.
3. Set `TELEGRAM_BOT_TOKEN`, `PUBLIC_BASE_URL`, `FACEIT_API_KEY`, `ICAFE_API_BASE_URL`, `ICAFE_API_KEY`, `ICAFE_CLUB_ID`, and `FERNET_KEY`. Admin credentials are only for the optional monitoring panel; the automated participant flow does not require admin approval. Set `ADMIN_PASSWORD` only if you intend to use that panel. Keep all keys secret.
4. Start the service: `docker compose up -d --build`.
5. Registration runs without opening the admin panel. The panel is optional for monitoring; if used, keep it behind HTTPS and restrict access.
6. Check `/health`. `registration_ready` reports whether the Telegram, FACEIT, iCafe, HTTPS and encryption settings are present. `full_automation_ready` remains false until level checks, iCafe session matching and automatic crediting are integrated. The endpoint never returns secret values.

Without a Telegram token, the web panel still runs, but registration and notifications are disabled. Steam linking requires a publicly reachable HTTPS origin matching `PUBLIC_BASE_URL`. The panel port is bound to localhost by default; configure your reverse proxy accordingly.

## API credentials

- `FACEIT_API_KEY` is the club's server-side FACEIT Data API key. The bot uses it to resolve a profile, check the 100-match eligibility rule and compare the FACEIT-linked SteamID with Steam OpenID.
- `ICAFE_API_BASE_URL`, `ICAFE_API_KEY` and `ICAFE_CLUB_ID` are for the provider API contract in [automatic-verification.md](docs/automatic-verification.md). The current bot flow uses the API to confirm the member at registration. Session matching and credit operations still need integration into level verification.
- No Steam Web API key is required for the existing linking flow. Steam ownership is checked with OpenID; the participant's Game Authentication Code is encrypted using `FERNET_KEY`.

Do not commit `.env`, tokens, passwords, database files, participant evidence or real API keys. Back up the Fernet key securely; losing it means previously saved Steam codes cannot be decrypted.

## Participant flow

- Send `/start` in Telegram; share your own phone number, enter your iCafe login and provide your FACEIT profile URL.
- The server checks the FACEIT profile and its CS2 match history through the FACEIT API. A participant cannot enter or change the match count manually.
- Open the short-lived HTTPS Steam connection link, sign in through Steam OpenID, then enter the Game Authentication Code and latest `CSGO-` match-sharing code on that page. Never send either code in Telegram.
- After the iCafe member, FACEIT profile and Steam account checks pass, the bot activates the registration without an admin approval. SteamID must match the Steam account linked to the verified FACEIT profile.
- Use `/task` to see the current level, `/submit` to send proof, `/status` to see progress and `/leaderboard` for standings.
- Steam and FACEIT bindings cannot be removed or switched once linked. Level proof is still manually reviewed in this version.

## Admin panel and rewards

The authenticated panel includes registration review, pending evidence, participant progress, rewards, leaderboard and audit history. It shows each participant's iCafe login beside review and reward records. Approving a level records its completion time, advances the participant and creates a reward instruction due 24 hours later. Admins must manually credit the iCafe balance and then mark the reward as paid; the bot does not claim payment occurred automatically. Overdue rewards are flagged and sent to the configured admin chat.

## Season tasks and verification limits

All 45 tasks are in `app/tasks.json`. FACEIT API eligibility is currently checked during registration only. Screenshots, level-specific match criteria and club-computer attendance are still manually reviewed; the app does not yet compare match timestamps with iCafe session logs.

The SQLite database lives in the persistent Docker volume `winterpass-data`. Back it up regularly. Public `/leaderboard` exposes participant nicknames and progress only.

## Reward arithmetic

The rules PDF lists 10,000 UZS per level in levels 2–15 plus a 100,000 UZS milestone at level 15; 15,000 per level in levels 16–30 plus a 100,000 milestone at level 30; and 20,000 per level in levels 31–45 plus an additional 200,000 UZS at the final level. This produces 1,065,000 UZS in total level and milestone credits, while the PDF's printed all-level total is 865,000 UZS. The app follows the individual line items (the explicit extra 200,000 at level 45). Confirm this arithmetic with the club before launching the promotion. Knife/AK-47 season prizes are not cash rewards; final placement is shown on the leaderboard for staff to award under the published rules.

## Security

Use unique admin passwords, restrict panel network access and serve it behind TLS. Bot token, API key and database stay server-side. Steam Game Authentication Codes are encrypted with `FERNET_KEY` and excluded from admin API responses. Steam is verified with OpenID; one-time setup links expire after 20 minutes. Once linked, SteamID and FACEIT profile are locked to that participant's pass and cannot be detached or switched. `/connectsteam` can refresh the match-history code only after confirming the same Steam account. Progress stays on the original Telegram participant record. Evidence retrieval is admin-authenticated.

