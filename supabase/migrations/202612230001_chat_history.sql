-- 브라우저용 공개 API와 분리된 서버 전용 기록이다.
create schema if not exists course_chat;
revoke all on schema course_chat from public;

create table if not exists course_chat.turns (
    turn_id uuid primary key,
    conversation_id uuid not null,
    turn_number integer not null check (turn_number > 0),
    messages jsonb not null check (jsonb_typeof(messages) = 'array'),
    recorded_at timestamptz not null default now(),
    unique (conversation_id, turn_number)
);
revoke all on course_chat.turns from public;
