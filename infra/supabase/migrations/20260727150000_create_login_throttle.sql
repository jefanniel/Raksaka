-- Progressive login throttling (PRD section 3.5, revised design).
--
-- The PRD as originally written describes a hard lockout after 5 failed
-- attempts. That design has a DoS flaw: an attacker who only knows a
-- victim's email (no password needed) can lock the victim out entirely by
-- spamming failed login attempts against that email from anywhere.
--
-- This table instead backs a progressive DELAY, not a lockout: the first 2
-- failed attempts are free, then each subsequent attempt requires waiting
-- longer (2s, 4s, 8s, 16s, 32s, capped at 60s) since the previous failure
-- before another attempt is accepted. The legitimate account owner is never
-- fully locked out, only slowed down, while brute-forcing at scale remains
-- impractical. See src/auth/service.py for the delay calculation.
--
-- Keyed by email (not user_id): this must also throttle attempts against
-- emails that do not correspond to any account, to avoid the throttle
-- behavior itself leaking whether an account exists.
--
-- RLS enabled with no policies defined: only the service-role client
-- (which bypasses RLS) should ever touch this table. No end-user client,
-- authenticated or anonymous, should read or write it directly.

create table login_throttle (
  email text primary key,
  failed_count integer not null default 0,
  last_attempt_at timestamptz not null default now()
);

alter table login_throttle enable row level security;

comment on table login_throttle is 'Tracks consecutive failed login attempts per email for progressive delay throttling (not hard lockout). Service-role access only, see src/auth/service.py.';