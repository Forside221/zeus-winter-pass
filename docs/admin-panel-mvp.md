# Admin panel MVP

## Primary navigation
- Overview
- Registrations
- Evidence review
- Participants
- Rewards
- Leaderboard
- Audit history

## Evidence review card
Show participant display name and private account details to authorized admins, current level, exact task text, received timestamp, evidence preview/link, previous attempts and whether the task has a reward. Actions: Approve, Reject, Request more evidence. Rejection and follow-up actions require an explanation.

## Approval transaction
In a single database transaction:
1. Verify participant is active and submission matches current_level.
2. Mark submission approved and record reviewer and review time.
3. Advance current_level by one, unless level 45 is complete.
4. Create the level reward with a due time 24 hours after approval, when reward_amount_uzs is greater than zero.
5. Write an audit record.

## Reward queue
Columns: participant, phone (admin-only), Steam/FACEIT nick, level, amount, approved time, due time, remaining time and payment status. Marking paid requires an admin action and records who did it and when. A scheduled job flags unpaid rewards after due_at and sends an admin reminder; it must never mark rewards paid itself.

## Leaderboard
Display nickname, completed level, and level completion time. Sort by completed level descending and completion time ascending. Never include phone number, Telegram ID, or private profile data in public output.

## Access and safety
- Require authenticated admin accounts.
- Separate read-only reviewer access from reward-payment actions when practical.
- Keep an append-only audit trail for all state changes.
- Validate links and restrict uploads by type and size.
- Avoid placing Telegram bot tokens or database credentials in source control.
