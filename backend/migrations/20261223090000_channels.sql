-- WhatsApp tickets (through Twilio), SMS notifications, and auto-close of quiet tickets.

alter table tickets add column channel text not null default 'email'
  check (channel in ('email', 'whatsapp'));
alter table tickets add column customer_phone text;           -- E.164, e.g. +263771234567
alter table tickets add column closed_reason text check (closed_reason in ('colleague', 'expired'));
alter table tickets alter column gmail_thread_id drop not null;  -- WhatsApp tickets have none
alter table tickets alter column customer_email set default '';
update tickets set closed_reason = 'colleague' where status = 'closed';
alter table tickets add constraint tickets_channel_key check (
  (channel = 'email' and gmail_thread_id is not null)
  or (channel = 'whatsapp' and customer_phone is not null));
-- One open WhatsApp conversation per number; after it is closed the next message opens a new one.
create unique index tickets_open_whatsapp_idx on tickets (customer_phone)
  where channel = 'whatsapp' and status <> 'closed';

-- gmail_message_id is the provider's message id: a Gmail id, or a Twilio SID (SM.../MM...).
comment on column messages.gmail_message_id is 'Provider message id: Gmail id or Twilio SID';
alter table messages add column channel text not null default 'email'
  check (channel in ('email', 'whatsapp'));
alter table messages add column delivery_status text;          -- Twilio: queued, sent, delivered, read, failed...

create or replace function ticket_first_thread() returns trigger language plpgsql as $$
begin
  if new.gmail_thread_id is not null then
    insert into ticket_threads (gmail_thread_id, ticket_id) values (new.gmail_thread_id, new.id)
    on conflict (gmail_thread_id) do nothing;
  end if;
  return new;
end $$;

create table sms_notifications (
  id bigint generated always as identity primary key,
  ticket_id bigint not null references tickets (id) on delete cascade,
  kind text not null check (kind in ('closed', 'expired')),
  closed_at timestamptz not null,                  -- which close this is about
  to_phone text not null,
  body text not null,
  twilio_sid text unique,
  status text not null default 'queued',
  error text,
  created_at timestamptz not null default now(),
  unique (ticket_id, kind, closed_at)
);
create index sms_notifications_ticket_idx on sms_notifications (ticket_id);

alter table sla_settings add column auto_close_days int not null default 7
  check (auto_close_days between 0 and 90);       -- 0 = never
