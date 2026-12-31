begin;
create table integrity_events (
 id text primary key,
 competition_id text not null references competitions on delete cascade,
 team_id text not null, user_id text not null references profiles,
 problem_id text references problems on delete cascade,
 submission_id text references submissions on delete cascade,
 other_team text references teams, other_submission text references submissions on delete cascade, language text,
 kind text not null, occurred bigint not null, received bigint not null,
 client_key text not null, amount integer, evidence text,
 reason text, status text check(status in ('open','reviewing','resolved','dismissed')),
 notes text not null default '', reviewer text references profiles, reviewed bigint,
 foreign key(team_id,competition_id) references teams(id,competition_id) on delete cascade,
 unique(competition_id,team_id,user_id,client_key)
);
create index integrity_timeline on integrity_events(competition_id,occurred desc,id);
create index integrity_person on integrity_events(competition_id,user_id,team_id,kind,occurred);
create index integrity_reviews on integrity_events(competition_id,status);
-- PostgreSQL only
alter table public.integrity_events enable row level security;
revoke all on public.integrity_events from public, anon, authenticated;
-- Schedule with pg_cron as the owner. Bound each transaction on busy projects.
create function public.purge_expired_integrity() returns integer
language plpgsql security invoker set search_path = '' as $$
declare deleted integer;
begin
 delete from public.integrity_events where id in (
   select i.id from public.integrity_events i
   join public.competitions c on c.id=i.competition_id
   join public.competition_settings s on s.competition_id=c.id
   where c.ends is not null and c.ends + 86400000::bigint *
     coalesce((s.config::jsonb #>> '{integrity,retention_days}')::integer,14)
     <= extract(epoch from now()) * 1000 limit 5000
 );
 get diagnostics deleted = row_count;
 return deleted;
end;
$$;
revoke all on function public.purge_expired_integrity() from public, anon, authenticated;
commit;
