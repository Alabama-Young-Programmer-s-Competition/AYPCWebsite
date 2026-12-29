begin;
create table judge_worker_heartbeat (
 id integer primary key check (id = 1),
 seen_at bigint not null
);
-- PostgreSQL only
alter table public.judge_worker_heartbeat enable row level security;
revoke all on public.judge_worker_heartbeat from public, anon, authenticated;
commit;
