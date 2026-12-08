# Zeus Winter Pass

Telegram bot and administrator panel for the Zeus Gaming Club 2026–2027 CS2 pass.

## Participant registration

1. The bot shows the pass rules before collecting registration information. The participant must press **Roziman** or send `/agree` to continue.
2. The participant shares their own phone number, enters their iCafe login, provides their FACEIT profile and Steam profile link, then submits the two CS2 match-history codes on a secure page. Steam sign-in is not required.
3. The participant is told that Telegram, iCafe, FACEIT and Steam accounts cannot be changed during the season once linked. Duplicate iCafe logins, FACEIT IDs and Steam IDs are rejected.
4. iCafe is not integrated by API: the bot does not verify iCafe membership, balance, top-ups or club sessions. It stores the iCafe login only so staff can pay a reward to the right account.

The Steam profile link is resolved to a SteamID and must match the Steam account linked to the participant's FACEIT profile. Numeric `/profiles/<SteamID>` links work directly; vanity `/id/<name>` links are resolved using `STEAM_WEB_API_KEY`. The participant never signs in to Steam or shares their Steam password. Steam Game Authentication and match-sharing codes are submitted only on the bot's HTTPS connection page; the authentication code is encrypted with `FERNET_KEY`. The FACEIT profile and CS2 match eligibility are checked using the club's server-side `FACEIT_API_KEY`.

## Rewards and group report

Level completion creates a manual reward record. The participant is told the reward will be credited to the saved iCafe login within 24 hours. A staff member makes the actual iCafe balance credit and marks the reward as paid in the admin panel.

When online, every day at **04:00 Asia/Tashkent** the bot queues a report and delivers it to the configured Telegram group. The report lists unpaid and overdue rewards. If the service wakes later that day, it queues the report on waking. Each item includes the participant name, iCafe login, level, amount, reward record ID and Telegram ID; the report also includes the total. Add the bot to the group and set `ADMIN_CHAT_ID` to the group's chat ID in Render or `.env`. The bot must be allowed to send messages in the group.

## Admin panel

The panel includes registration review, evidence review, participant progress, reward records, leaderboard and audit history. Level 1 needs only the participant’s confirmation. For supported gameplay tasks, /check matches the linked player’s FACEIT CS2 statistics to the current task. Premier levels 2, 8, 17 and 26 require evidence review. For other gameplay levels, missing statistics can also be checked by staff via /submit. Level 39 inspects the most recent eight eligible wins with available player statistics. All iCafe payouts remain manual. The admin panel's **“Balansga o‘tkazildi”** action records completion and notifies the participant; it does not transfer money automatically.

## Deploy on Render

The repository includes `render.yaml` (persistent disk) and `render-free.yaml` (temporary trial without persistent storage). Connect the private GitHub repository to Render and configure:

- `TELEGRAM_BOT_TOKEN`
- `ADMIN_CHAT_ID` — the payout report group's chat ID
- `PUBLIC_BASE_URL` — the HTTPS service URL used for Steam linking
- `STEAM_WEB_API_KEY` — server key for Valve’s match-sharing endpoint
- `ADMIN_PASSWORD` — required for staff to review evidence and mark payouts. Default username: admin.
- `FACEIT_API_KEY`
- `FERNET_KEY`

No iCafe API credentials are needed. For real participant data, use a persistent disk and back it up. Render's free service may sleep and its local storage is ephemeral.

## Local setup

Requirements: Docker Engine with the Compose plugin, Telegram bot token, FACEIT Data API key, public HTTPS URL for Steam linking, and Fernet key.

1. Copy `.env.example` to `.env`.
2. Fill the configuration values above. Generate a Fernet key with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
3. Add the bot to the payout group and set `ADMIN_CHAT_ID` to that group's chat ID.
4. Start with `docker compose up -d --build`.
5. Check `/health`. It reports configuration presence without returning secrets.

Keep the tracked empty template free of secrets. Never commit credentials in `.env`, bot tokens, API keys, passwords, the database, or participant evidence. Keep the Fernet key stable and backed up; changing it prevents saved Steam codes from being decrypted.

## Commands

- `/start` — view rules and begin registration
- `/agree` — accept the rules and continue
- `/task` — show the current task
- `/check` — complete level 1 or check eligible FACEIT statistics
- `/submit` — send task evidence
- `/status` — show pass progress
- `/leaderboard` — show standings
- `/connectsteam` — refresh match-history access for the same linked Steam account
