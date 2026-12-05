# Zeus Winter Pass

Private project for the Zeus Gaming Club Winter Pass (2026–2027): Telegram participant bot and administrator web panel.

## Product flow

1. Participant registers through Telegram with phone, Steam profile and FACEIT profile.
2. Administrator reviews and approves registration in the web panel.
3. The bot shows the current level and task.
4. Participant sends evidence (image or URL) through Telegram.
5. Submission appears in the review queue with participant, level, task, evidence and timestamps.
6. Administrator approves, rejects with a reason, or requests more evidence.
7. Approval advances the participant. Any reward is recorded as pending and due within 24 hours.
8. Administrator marks the iCafe balance credit as paid. Every action is audited.
9. Leaderboard shows nicknames and progress without exposing phone numbers.

## MVP architecture

- Telegram Bot API: registration, task delivery, evidence submission and status updates.
- Admin web panel: registrations, evidence review, reward queue, participant profiles and leaderboard.
- PostgreSQL: one source of truth shared by bot and panel.
- Private object storage for uploaded evidence.
- Role-based admin access and audit log for approvals, rejections and payments.

The bot must not claim a reward is paid automatically. An administrator marks it paid after crediting the iCafe account. FACEIT match evidence can initially be reviewed manually.

## Competition rules to encode

- Season: 2026-12-15 through 2027-02-28.
- Levels unlock sequentially; each match can count for one level only.
- One pass is bound to one phone number, Steam account and FACEIT account.
- FACEIT tasks require opponents' average level to be no more than two levels below the participant.
- Consecutive-match tasks require uninterrupted profile history.
- Staff confirms play on club computers.
- Rewards are non-transferable iCafe balance, not cash.
- Reward amounts and milestone rewards must match the official rules PDF.

## Delivery stages

1. Confirm reward table and edge cases against the official rules document.
2. Implement data model, registration and admin approval.
3. Implement task submissions, evidence review and level progression.
4. Implement reward ledger, 24-hour reminders and leaderboard.
5. Add deployment, backups and optional FACEIT API integration.

## Configuration

Never commit bot tokens, database passwords, or other secrets. Use environment variables and exclude local .env files from version control.
