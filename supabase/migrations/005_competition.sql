begin;
create table problem_assets (
 problem_id text references problems on delete cascade,
 kind text check(kind in ('pdf','png')), content text not null,
 primary key(problem_id,kind)
);
create table clarification_replies (
 id text primary key, question_id text not null references clarification_requests on delete cascade,
 parent_id text not null, author text not null references profiles,
 staff integer not null, message text not null, sent bigint not null
);
create index discussion on clarification_replies(question_id,sent);
create index competition_history on submissions(competition_id,submitted desc,id);
create index roster_history on submissions(team_id,submitted desc,id);
create index event_messages on clarification_requests(competition_id,updated desc);
create index event_notices on announcements(competition_id,sent desc);
-- PostgreSQL only
alter table problem_assets enable row level security;
alter table clarification_replies enable row level security;
revoke all on problem_assets,clarification_replies from public,anon,authenticated;
commit;
