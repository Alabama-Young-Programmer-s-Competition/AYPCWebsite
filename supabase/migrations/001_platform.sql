-- Application data is accessible only via the trusted API database connection.
begin;
create table organizations (
 id text primary key, name text not null, created_at timestamp default current_timestamp
);
insert into organizations(id,name) values ('aypc','Alabama Young Programmer''s Competition');
create table profiles (
 id text primary key, email text unique not null, organization_id text default 'aypc' references organizations,
 admin integer not null default 0, disabled integer not null default 0, created_at timestamp default current_timestamp
);
create table competitions (
 id text primary key, organization_id text not null references organizations, name text not null,
 state text not null check(state in ('draft','registration','ready','live','finished','published','archived')),
 started bigint, ends bigint, frozen text, created_at timestamp default current_timestamp
);
create table competition_settings (
 competition_id text primary key references competitions on delete cascade, config text not null
);
create table competition_staff (
 competition_id text references competitions on delete cascade, user_id text references profiles,
 primary key(competition_id,user_id)
);
create table divisions (
 id text primary key, competition_id text not null references competitions on delete cascade,
 name text not null, eligibility text not null, restricted integer not null default 0,
 unique(competition_id,name)
);
create table teams (
 id text primary key, competition_id text not null references competitions, division_id text not null references divisions,
 name text not null, school text not null, invite text unique not null, approved integer not null,
 created_at timestamp default current_timestamp, unique(competition_id,name), unique(id,competition_id)
);
create table team_members (
 team_id text not null, competition_id text not null, user_id text references profiles,
 foreign key(team_id,competition_id) references teams(id,competition_id) on delete cascade,
 primary key(competition_id,user_id)
);
create index by_team on team_members(team_id);
create table problems (
 id text primary key, competition_id text not null references competitions, code text not null, position integer not null,
 body text not null, reference_source text not null, reference_language text not null,
 created_at timestamp default current_timestamp, unique(competition_id,code)
);
create table problem_divisions (
 problem_id text references problems on delete cascade, division_id text references divisions on delete cascade,
 primary key(problem_id,division_id)
);
create table test_cases (
 id text primary key, problem_id text not null references problems on delete cascade,
 stdin text not null, expected text not null, position integer not null, unique(problem_id,position)
);
create table submissions (
 id text primary key, competition_id text not null references competitions, team_id text references teams,
 user_id text not null references profiles, problem_id text not null references problems,
 language text not null, source text not null, submitted bigint not null, verdict text not null,
 passed integer not null default 0, total integer not null, attempt integer not null default 1,
 request_id text not null, unique(user_id,competition_id,request_id)
);
create index history on submissions(competition_id,submitted,team_id);
create table judging_jobs (
 id text primary key, submission_id text not null references submissions on delete cascade,
 case_id text not null references test_cases, attempt integer not null,
 token text, lease text, due bigint not null, failures integer not null default 0,
 polls integer not null default 0, unique(submission_id,case_id,attempt)
);
create index ready_jobs on judging_jobs(due);
create table submission_test_results (
 submission_id text references submissions on delete cascade, case_id text references test_cases,
 attempt integer not null, verdict text not null, details text not null,
 created_at timestamp default current_timestamp, primary key(submission_id,case_id,attempt)
);
create table announcements (
 id text primary key, competition_id text not null references competitions, author text references profiles,
 message text not null, sent bigint not null
);
create table clarification_requests (
 id text primary key, competition_id text not null references competitions, team_id text references teams,
 problem_id text references problems on delete set null, author text references profiles, message text not null,
 answer text, shared integer default 0, resolved integer default 0, sent bigint not null, updated bigint not null
);
create table audit_logs (
 id text primary key, competition_id text references competitions, actor text references profiles,
 action text not null, target text not null, created_at timestamp default current_timestamp
);
create table rate_limits (
 bucket text primary key, hits integer not null, expires bigint not null
);
-- PostgreSQL only
alter table profiles add column auth_id uuid generated always as (id::uuid) stored;
alter table profiles add constraint auth_profile foreign key(auth_id) references auth.users(id);
do $$
declare t text;
begin
 foreach t in array array['organizations','profiles','competitions','competition_settings',
 'competition_staff','divisions','teams','team_members','problems','problem_divisions','test_cases',
 'submissions','judging_jobs','submission_test_results','announcements','clarification_requests',
 'audit_logs','rate_limits'] loop
   execute format('alter table public.%I enable row level security',t);
   execute format('revoke all on public.%I from public, anon, authenticated',t);
 end loop;
end $$;
grant select on profiles to authenticated;
create policy own_profile on profiles for select to authenticated using (id=auth.uid()::text);
commit;
