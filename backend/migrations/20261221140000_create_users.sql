create table users (
  id bigint generated always as identity primary key,
  email text not null unique,
  full_name text not null default '',
  password_hash text not null,
  role text not null default 'agent' check (role in ('admin', 'agent')),
  active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
