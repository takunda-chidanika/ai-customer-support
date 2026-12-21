-- SLA rules (targets, business hours, public holidays), the escalation time, and the audit log.

-- ---------- SLA ----------
create table sla_settings (
  id smallint primary key default 1 check (id = 1),
  at_risk_percent int not null default 75 check (at_risk_percent between 10 and 99),
  updated_at timestamptz not null default now()
);
insert into sla_settings default values;

-- weekday: 1 = Monday ... 7 = Sunday (ISO). No row = closed all day.
create table business_hours (
  weekday smallint primary key check (weekday between 1 and 7),
  opens time not null,
  closes time not null,
  check (opens < closes)
);
insert into business_hours (weekday, opens, closes) values
  (1, '08:00', '17:00'), (2, '08:00', '17:00'), (3, '08:00', '17:00'),
  (4, '08:00', '17:00'), (5, '08:00', '17:00'), (6, '08:00', '13:00');

create table holidays (
  day date primary key,
  name text not null
);
-- Zimbabwe public holidays. Admins keep this list up to date on the SLA rules page.
insert into holidays (day, name) values
  ('2026-12-22', 'Unity Day'),
  ('2026-12-25', 'Christmas Day'),
  ('2026-12-26', 'Boxing Day'),
  ('2027-01-01', 'New Year''s Day'),
  ('2027-02-21', 'National Youth Day'),
  ('2027-02-22', 'National Youth Day (observed)'),
  ('2027-03-26', 'Good Friday'),
  ('2027-03-27', 'Holy Saturday'),
  ('2027-03-29', 'Easter Monday'),
  ('2027-04-18', 'Independence Day'),
  ('2027-04-19', 'Independence Day (observed)'),
  ('2027-05-01', 'Workers'' Day'),
  ('2027-05-25', 'Africa Day'),
  ('2027-08-09', 'Heroes'' Day'),
  ('2027-08-10', 'Defence Forces Day'),
  ('2027-12-22', 'Unity Day'),
  ('2027-12-25', 'Christmas Day'),
  ('2027-12-26', 'Boxing Day'),
  ('2027-12-27', 'Boxing Day (observed)');

-- section null = the default target for that clock. Minutes are business minutes.
create table sla_targets (
  id bigint primary key generated always as identity,
  clock text not null check (clock in ('first_response', 'pickup', 'close')),
  section text,
  minutes int not null check (minutes > 0)
);
create unique index sla_targets_clock_section_idx on sla_targets (clock, coalesce(section, ''));
insert into sla_targets (clock, section, minutes) values
  ('first_response', null, 30),
  ('pickup', null, 240),
  ('close', null, 960),
  ('pickup', 'orders-and-payments', 120);

-- When the ticket last went to a colleague: the pickup clock starts here.
alter table tickets add column escalated_at timestamptz;
update tickets t set escalated_at = coalesce(
  (select min(m.created_at) from messages m where m.ticket_id = t.id and m.direction = 'out'),
  t.updated_at)
where t.status in ('escalated', 'closed');
create index tickets_escalated_at_idx on tickets (escalated_at);

-- ---------- audit log ----------
create table audit_log (
  id bigint primary key generated always as identity,
  at timestamptz not null default now(),
  actor_id bigint references users (id) on delete set null,
  actor_label text not null,          -- name <email>, or 'system'; kept if the user is deleted
  action text not null,               -- e.g. ticket.closed, kb.entry_updated, auth.login_failed
  entity_type text,
  entity_id text,
  summary text not null,
  changes jsonb,
  ip text
);
create index audit_log_at_idx on audit_log (at desc);
create index audit_log_entity_idx on audit_log (entity_type, entity_id);
create index audit_log_actor_idx on audit_log (actor_id);
create index audit_log_action_idx on audit_log (action);

-- Append-only: rows can be added, never changed or removed.
-- (on delete set null of actor_id is allowed: it keeps actor_label, the readable record.)
create function audit_log_append_only() returns trigger language plpgsql as $$
begin
  if tg_op = 'UPDATE'
     and new.actor_id is null and old.actor_id is not null
     and (new.id, new.at, new.actor_label, new.action, new.entity_type, new.entity_id,
          new.summary, new.changes, new.ip)
         is not distinct from
         (old.id, old.at, old.actor_label, old.action, old.entity_type, old.entity_id,
          old.summary, old.changes, old.ip) then
    return new;
  end if;
  raise exception 'audit_log is append-only';
end;
$$;
create trigger audit_log_no_update before update or delete on audit_log
  for each row execute function audit_log_append_only();
