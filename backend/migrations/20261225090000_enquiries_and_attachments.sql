-- Enquiries vs tickets, and stored attachments (photos, videos, voice notes, PDFs).

-- A conversation starts as an enquiry (someone asking for information, answered by the
-- assistant). It becomes a ticket, for good, once it needs a colleague: escalated, answered or
-- reopened by staff, or turned into a ticket on the dashboard.
alter table tickets add column kind text not null default 'enquiry'
  check (kind in ('enquiry', 'ticket'));
alter table tickets add column promoted_at timestamptz;

update tickets t set kind = 'ticket', promoted_at = coalesce(t.escalated_at, t.closed_at, t.updated_at)
where t.escalated_at is not null
   or t.closed_reason = 'colleague'
   or exists (select 1 from messages m where m.ticket_id = t.id and m.source in ('dashboard', 'gmail'));

create index tickets_kind_idx on tickets (kind, status);

-- Files that came with a message, or that a colleague sent. Stored under MEDIA_DIR as
-- {ticket_id}/{uuid}.{ext}; the customer's filename is only shown, never used as a path.
create table attachments (
  id bigint generated always as identity primary key,
  message_id bigint not null references messages (id) on delete cascade,
  ticket_id bigint not null references tickets (id) on delete cascade,
  direction text not null check (direction in ('in', 'out')),
  filename text not null default '',
  content_type text not null,
  size_bytes int not null check (size_bytes >= 0),
  sha256 text not null,
  storage_path text not null unique,
  source text not null check (source in ('whatsapp', 'gmail', 'dashboard')),
  -- Staff-only description of a photo, written by the vision model. Never sent to customers.
  ai_note text,
  ai_note_status text check (ai_note_status in ('pending', 'done', 'failed', 'skipped')),
  created_at timestamptz not null default now()
);

create index attachments_message_idx on attachments (message_id);
create index attachments_ticket_idx on attachments (ticket_id);
