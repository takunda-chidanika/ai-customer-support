-- Colleagues close tickets from the dashboard; record who replied and who closed.
alter table tickets drop constraint tickets_status_check;
alter table tickets add constraint tickets_status_check
  check (status in ('open', 'answered', 'escalated', 'closed'));
alter table tickets add column closed_at timestamptz;
alter table tickets add column closed_by bigint references users (id) on delete set null;

alter table messages add column sent_by bigint references users (id) on delete set null;

-- Notification bell: items newer than this are unread for the user.
alter table users add column notifications_seen_at timestamptz;

create index tickets_updated_at_idx on tickets (updated_at);
create index events_created_at_idx on events (created_at);
