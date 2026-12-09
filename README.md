# Zeus Winter Pass

Telegram bot and administrator panel for the Zeus Gaming Club Winter Pass.

## How it works

1. Participants agree to the rules, share their phone number, enter the iCafe login for their reward, and provide a FACEIT profile link.
2. The bot validates the FACEIT profile using the club's FACEIT Data API key and confirms at least 100 CS2 matches. One Telegram account, one iCafe login and one FACEIT profile are allowed per participant. Linked accounts cannot be changed after registration.
3. All 45 tasks are checked automatically from FACEIT CS2 match history and statistics. No screenshots or manual task review are used.
4. When a level passes, the bot opens the next level and creates a reward due within 24 hours. Staff manually add the bonus to the participant's iCafe balance and mark it paid in the admin panel.
5. The bot sends the daily 04:00 Asia/Tashkent reward report to the configured Telegram group. The report includes participant, iCafe login, level, bonus, due time and Telegram ID.

## Configuration

Set these environment variables in Render or `.env`:

- `TELEGRAM_BOT_TOKEN` — Telegram bot token.
- `ADMIN_CHAT_ID` — Telegram group chat ID for daily reward reports.
- `ADMIN_PASSWORD` — administrator panel password. Username defaults to `admin`; optionally set `ADMIN_USER`.
- `FACEIT_API_KEY` — server-side FACEIT Data API key.
- `DB_PATH` — database file path. On Render, use `/data/winterpass.db` and attach a persistent disk.

The iCafe API is not required. The iCafe login is collected so staff can credit the correct account manually.

## Run locally

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

For durable participant and reward data in production, attach a persistent disk and back it up. The admin panel is available at `/admin`; `/health` reports bot and FACEIT configuration status. A configured API key is not proof that every FACEIT statistic required by every level is available; missing data fails closed, and live task-stat coverage must be checked before the pass is advertised as fully operational.

## Security

Keep `.env` and all credentials out of Git. Never commit the Telegram token, FACEIT API key, administrator password, database or participant data.
