-- Auto-assignment of escalated tickets, reminders for agents who are away, and a record of
-- which knowledge base entries came from the files (so new file entries load on `up`).

-- Presence: touched (at most once a minute) on every authenticated request.
alter table users add column last_seen_at timestamptz;
alter table users add column last_assigned_at timestamptz;

alter table tickets add column assigned_to bigint references users (id) on delete set null;
alter table tickets add column assigned_at timestamptz;
alter table tickets add column reminded_at timestamptz;
create index tickets_assigned_idx on tickets (assigned_to, status);

alter table sla_settings add column auto_assign boolean not null default true;
alter table sla_settings add column remind_after_minutes int not null default 15
  check (remind_after_minutes between 5 and 240);
-- 0: never move a ticket to another agent.
alter table sla_settings add column reassign_after_minutes int not null default 30
  check (reassign_after_minutes between 0 and 480);

-- Entries loaded from resources/knowledge_base. Entries already in the table count as loaded,
-- so ones an admin deleted are not brought back.
create table knowledge_base_seeded (
  section text not null,
  title text not null,
  seeded_at timestamptz not null default now(),
  primary key (section, title)
);
insert into knowledge_base_seeded (section, title) select section, title from knowledge_base
on conflict do nothing;
