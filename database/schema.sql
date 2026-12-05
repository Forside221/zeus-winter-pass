-- Initial PostgreSQL schema for Zeus Winter Pass MVP.
-- Phone numbers and Telegram IDs must remain private; never expose them in leaderboard responses.

CREATE TYPE participant_status AS ENUM ('pending', 'active', 'rejected', 'disqualified');
CREATE TYPE submission_status AS ENUM ('pending', 'approved', 'rejected', 'needs_more_evidence');
CREATE TYPE reward_status AS ENUM ('pending', 'paid', 'overdue');

CREATE TABLE participants (
    id BIGSERIAL PRIMARY KEY,
    telegram_user_id BIGINT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    phone_number TEXT NOT NULL,
    steam_profile_url TEXT NOT NULL,
    faceit_profile_url TEXT NOT NULL,
    faceit_matches_at_registration INTEGER NOT NULL DEFAULT 0,
    status participant_status NOT NULL DEFAULT 'pending',
    current_level SMALLINT NOT NULL DEFAULT 1 CHECK (current_level BETWEEN 1 AND 45),
    approved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE levels (
    level SMALLINT PRIMARY KEY CHECK (level BETWEEN 1 AND 45),
    stage TEXT NOT NULL,
    task_title TEXT NOT NULL,
    task_details TEXT NOT NULL,
    reward_amount_uzs INTEGER NOT NULL DEFAULT 0 CHECK (reward_amount_uzs >= 0),
    active BOOLEAN NOT NULL DEFAULT true
);

CREATE TABLE submissions (
    id BIGSERIAL PRIMARY KEY,
    participant_id BIGINT NOT NULL REFERENCES participants(id),
    level SMALLINT NOT NULL REFERENCES levels(level),
    status submission_status NOT NULL DEFAULT 'pending',
    evidence_type TEXT NOT NULL CHECK (evidence_type IN ('photo', 'url', 'document')),
    evidence_file_id TEXT,
    evidence_url TEXT,
    participant_note TEXT,
    admin_note TEXT,
    submitted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    reviewed_by TEXT,
    reviewed_at TIMESTAMPTZ,
    UNIQUE (participant_id, level, submitted_at)
);
CREATE INDEX submissions_queue_idx ON submissions(status, submitted_at);

CREATE TABLE used_matches (
    id BIGSERIAL PRIMARY KEY,
    participant_id BIGINT NOT NULL REFERENCES participants(id),
    submission_id BIGINT NOT NULL REFERENCES submissions(id),
    match_url TEXT NOT NULL,
    match_key TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (participant_id, match_key)
);

CREATE TABLE rewards (
    id BIGSERIAL PRIMARY KEY,
    participant_id BIGINT NOT NULL REFERENCES participants(id),
    level SMALLINT NOT NULL REFERENCES levels(level),
    amount_uzs INTEGER NOT NULL CHECK (amount_uzs > 0),
    status reward_status NOT NULL DEFAULT 'pending',
    due_at TIMESTAMPTZ NOT NULL,
    paid_at TIMESTAMPTZ,
    paid_by TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (participant_id, level)
);

CREATE TABLE audit_log (
    id BIGSERIAL PRIMARY KEY,
    admin_id TEXT NOT NULL,
    action TEXT NOT NULL,
    participant_id BIGINT REFERENCES participants(id),
    submission_id BIGINT REFERENCES submissions(id),
    reward_id BIGINT REFERENCES rewards(id),
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX audit_log_created_idx ON audit_log(created_at DESC);

CREATE VIEW public_leaderboard AS
SELECT display_name, current_level - CASE WHEN status = 'active' THEN 1 ELSE 0 END AS completed_level,
       approved_at, status
FROM participants
WHERE status = 'active'
ORDER BY completed_level DESC, approved_at ASC;
