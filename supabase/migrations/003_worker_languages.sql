begin;
create table judge_worker_languages (
 language text primary key check (language in ('python','c','cpp','java')),
 seen_at bigint not null
);
-- PostgreSQL only
alter table public.judge_worker_languages enable row level security;
revoke all on public.judge_worker_languages from public, anon, authenticated;
commit;
