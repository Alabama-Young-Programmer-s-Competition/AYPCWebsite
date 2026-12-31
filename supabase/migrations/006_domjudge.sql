begin;
alter table judging_jobs add column provider text not null default 'legacy' check(provider in ('legacy','domjudge'));
create index judge_provider_due on judging_jobs(provider,due);
commit;
