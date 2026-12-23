create schema if not exists course_chat;

create table if not exists course_chat.notifications (
    id uuid primary key default gen_random_uuid(),
    course_number integer not null,
    course_name text not null,
    starts_at timestamptz not null,
    application_url text,
    created_at timestamptz not null default now(),
    shown_at timestamptz,
    unique (course_number, starts_at)
);

create index if not exists pending_course_notifications
    on course_chat.notifications (starts_at)
    where shown_at is null;
