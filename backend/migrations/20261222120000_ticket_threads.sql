-- One ticket can span several Gmail threads (a reply Gmail filed as a new thread), and every
-- message of a thread is kept, including replies a colleague typed straight into Gmail.

create table ticket_threads (
  gmail_thread_id text primary key,
  ticket_id bigint not null references tickets (id) on delete cascade,
  added_at timestamptz not null default now()
);
create index ticket_threads_ticket_id_idx on ticket_threads (ticket_id);
insert into ticket_threads (gmail_thread_id, ticket_id, added_at)
select gmail_thread_id, id, created_at from tickets;

alter table messages add column gmail_thread_id text;
alter table messages add column rfc_message_id text;          -- the email's Message-ID header
alter table messages add column source text;                  -- who wrote it, see the check below
update messages m set gmail_thread_id = t.gmail_thread_id from tickets t where t.id = m.ticket_id;
update messages set source = case
  when direction = 'in' then 'customer'
  when sent_by is not null then 'dashboard'
  else 'assistant' end;
alter table messages alter column source set not null;
alter table messages add constraint messages_source_check
  check (source in ('customer', 'assistant', 'dashboard', 'gmail'));
create index messages_rfc_message_id_idx on messages (rfc_message_id);
create index tickets_customer_email_idx on tickets (lower(customer_email));

-- Every new ticket owns its first thread; messages saved without a source get one from
-- direction/sent_by (the demo seed and older code paths insert without it).
create function ticket_first_thread() returns trigger language plpgsql as $$
begin
  insert into ticket_threads (gmail_thread_id, ticket_id) values (new.gmail_thread_id, new.id)
  on conflict (gmail_thread_id) do nothing;
  return new;
end $$;
create trigger tickets_first_thread after insert on tickets
  for each row execute function ticket_first_thread();

create function message_default_source() returns trigger language plpgsql as $$
begin
  if new.source is null then
    new.source := case when new.direction = 'in' then 'customer'
                       when new.sent_by is not null then 'dashboard' else 'assistant' end;
  end if;
  return new;
end $$;
create trigger messages_default_source before insert on messages
  for each row execute function message_default_source();
