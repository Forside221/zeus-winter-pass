# Zeus Winter Pass

Telegram bot and administrator web panel for the Zeus Gaming Club 2026–2027 CS2 pass.

## Run it

Requirements: Docker Engine with the Docker Compose plugin and a Telegram bot token from BotFather.

1. Clone this private repository.
2. Copy `.env.example` to `.env`.
3. Set `TELEGRAM_BOT_TOKEN`, a long unique `ADMIN_PASSWORD`, the real public HTTPS origin in `PUBLIC_BASE_URL`, and a generated `FERNET_KEY`. Optionally set `ADMIN_CHAT_ID` (a private admin chat or group where the bot can send notifications). For separate admin logins, set `ADMIN_USERS_JSON` to a JSON map such as `{"owner":"long-password-1","reviewer":"long-password-2"}`; keep these values secret.
4. Start the service: `docker compose up -d --build`.
5. Open `http://localhost:8000/admin` and sign in with the configured admin username/password. The participant bot is available as soon as its token is configured.

Without a Telegram token, the web panel still runs, but Telegram registration and notifications are disabled. Check `/health` to see configuration status. Set `PUBLIC_BASE_URL` to the public HTTPS origin and set `FERNET_KEY` to a generated Fernet key for Steam connection. Do not expose the panel on the public internet over plain HTTP. Put it behind HTTPS and restrict admin access.

The SQLite database lives in the persistent Docker volume `winterpass-data`. Back it up regularly. Do not commit `.env`, tokens, passwords, database files, or participant evidence.

## Participant flow

- Send `/start` in Telegram; share your own phone number, enter your iCafe login, FACEIT profile and FACEIT match count (minimum 100). The match count is still participant-entered until the FACEIT API integration is configured.
- Open the short-lived HTTPS Steam connection link, sign in through Steam OpenID, then enter the Game Authentication Code and latest `CSGO-` match-sharing code on that page. Never send either code in Telegram.
- An admin reviews the registration in the panel and approves or rejects it.
- Use `/task` to see the current level, `/submit` to send its proof, `/status` to see progress and `/leaderboard` for standings.
- Proof may be an image, document, video or URL. FACEIT room IDs are recorded so a match cannot be reused for another level.
- Admin decisions notify the participant. Non-approval decisions require an explanation.

## Admin panel

The authenticated panel includes registration review, pending evidence, participant progress, rewards, leaderboard and audit history. It shows each participant's iCafe login beside review and reward records. Approving a level records its completion time, advances the participant and creates a reward due 24 hours later. Admins manually mark iCafe balance credits as paid; the bot never claims payment occurred automatically. Overdue rewards are flagged and sent to the configured admin chat.

## Season and tasks

All 45 tasks are in `app/tasks.json`. The bot stores one participant per Telegram account, phone, Steam profile and FACEIT profile. Screenshots and match evidence still require human review; FACEIT stats and club-computer attendance are not automatically verified.

## Reward note

The rules PDF lists 10,000 UZS per level in levels 2–15 plus a 100,000 UZS milestone at level 15; 15,000 per level in levels 16–30 plus a 100,000 milestone at level 30; and 20,000 per level in levels 31–45 plus an additional 200,000 UZS at the final level. This produces 1,065,000 UZS in total level and milestone credits, while the PDF's printed all-level total is 865,000 UZS. The app follows the individual line items (the explicit extra 200,000 at level 45). Confirm this arithmetic with the club before launching the promotion. Knife/AK-47 season prizes are not cash rewards; final placement is shown on the leaderboard for staff to award under the published rules.

## Security

Use unique admin passwords, restrict panel network access and serve it behind TLS. Bot token and database stay server-side. Steam Game Authentication Codes are encrypted with `FERNET_KEY` and are excluded from admin API responses. Steam is verified with OpenID; one-time setup links expire after 20 minutes. Once linked, SteamID and FACEIT profile are locked to that participant's pass and cannot be detached or switched. `/connectsteam` can refresh the match-history code only after confirming the same Steam account. Progress stays on the original Telegram participant record. Evidence retrieval is admin-authenticated. Public `/leaderboard` exposes nicknames and progress only.
