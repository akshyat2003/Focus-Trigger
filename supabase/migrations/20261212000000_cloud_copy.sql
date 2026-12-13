-- FocusTag cloud copy (Supabase).
--
-- The Raspberry Pi hub stays the source of truth and keeps working offline.
-- It pushes a read copy of what the admin dashboard shows into these tables
-- with the project's secret key, and picks up dashboard writes from
-- hub_requests, running them through its own audited API.
--
-- Browsers sign in with Supabase Auth and use the publishable key: everything
-- they can do is decided by the row level security policies below.
-- Raw card UIDs never reach this database (fingerprints only).

create schema if not exists private;
revoke all on schema private from public, anon, authenticated;

-- ------------------------------------------------------------------ admins
-- Who may use the hosted dashboard, and with which role. Managed from the
-- hub (python -m app.cli cloud-user ...) or the SQL editor, never by browsers.
create table public.admin_profiles (
  user_id      uuid primary key references auth.users (id) on delete cascade,
  email        text not null,
  display_name text,
  role         text not null check (role in ('SUPER_ADMIN', 'OPERATOR', 'VIEWER')),
  active       boolean not null default true,
  created_at   timestamptz not null default now()
);

create or replace function private.role_rank(r text) returns int
language sql immutable set search_path = '' as $$
  select case r when 'SUPER_ADMIN' then 2 when 'OPERATOR' then 1 when 'VIEWER' then 0 else -1 end
$$;

-- Role of the signed-in user, or null when they have no active profile.
create or replace function private.my_role() returns text
language sql stable security definer set search_path = '' as $$
  select p.role from public.admin_profiles p where p.user_id = (select auth.uid()) and p.active
$$;

grant usage on schema private to authenticated;
grant execute on function private.role_rank(text), private.my_role() to authenticated;

-- SQL editor helper for the first sign-in: create the user under
-- Authentication -> Users, then: select private.grant_admin('you@campus.edu', 'SUPER_ADMIN');
create or replace function private.grant_admin(p_email text, p_role text) returns text
language plpgsql security definer set search_path = '' as $$
declare uid uuid;
begin
  select id into uid from auth.users where lower(email) = lower(p_email);
  if uid is null then
    raise exception 'No Supabase Auth user with email %. Add it under Authentication -> Users first.', p_email;
  end if;
  insert into public.admin_profiles (user_id, email, role)
  values (uid, p_email, p_role)
  on conflict (user_id) do update set role = excluded.role, active = true;
  return p_email || ' is now ' || p_role;
end $$;
revoke execute on function private.grant_admin(text, text) from public, anon, authenticated;

-- ------------------------------------------------------------------ hub status
-- One row. The hub bumps seq and lists the snapshot keys it changed; open
-- dashboards subscribe to this row (Realtime) to know what to refetch, and
-- read last_seen_at to tell whether the hub is online.
create table public.hub_status (
  id            int primary key default 1 check (id = 1),
  hub_version   text,
  hub_url       text,
  last_seen_at  timestamptz,
  last_sync_at  timestamptz,
  seq           bigint not null default 0,
  changed_keys  text[] not null default '{}'
);

-- ------------------------------------------------------------------ snapshots
-- key is the hub API path the dashboard would have read, e.g. /overview,
-- /zones/<id>, /students/<id>. data is that endpoint's JSON response.
create table public.hub_snapshots (
  key        text primary key,
  data       jsonb not null,
  min_role   text not null default 'VIEWER' check (min_role in ('SUPER_ADMIN', 'OPERATOR', 'VIEWER')),
  hash       text not null,
  updated_at timestamptz not null default now()
);

-- ------------------------------------------------------------------ event log
create table public.tap_events (
  id          text primary key,
  commit_seq  bigint not null,
  received_at timestamptz,
  student_id  text,
  zone_id     text,
  reader_id   text,
  result      text,
  transition  text,
  data        jsonb not null
);
create index tap_events_seq_idx on public.tap_events (commit_seq desc);
create index tap_events_received_idx on public.tap_events (received_at desc);
create index tap_events_student_idx on public.tap_events (student_id, commit_seq desc);
create index tap_events_zone_idx on public.tap_events (zone_id, commit_seq desc);
create index tap_events_reader_idx on public.tap_events (reader_id, commit_seq desc);

create table public.audit_events (
  id         text primary key,
  created_at timestamptz not null,
  action     text not null,
  entity_id  text,
  data       jsonb not null
);
create index audit_events_created_idx on public.audit_events (created_at desc);
create index audit_events_entity_idx on public.audit_events (entity_id, created_at desc);
create index audit_events_action_idx on public.audit_events (action, created_at desc);

-- ------------------------------------------------------------------ write queue
-- The dashboard inserts a request (an admin API call); the hub claims it,
-- checks the requester's role from admin_profiles, runs it as that admin and
-- writes the HTTP status and JSON response back. A dashboard that gives up
-- waiting cancels the row, so nothing runs later by surprise.
create table public.hub_requests (
  id           uuid primary key default gen_random_uuid(),
  requested_by uuid not null default auth.uid() references auth.users (id) on delete cascade,
  method       text not null check (method in ('POST', 'PUT', 'PATCH', 'DELETE')),
  path         text not null check (path ~ '^/[A-Za-z0-9/_.-]*$' and length(path) <= 200),
  body         jsonb not null default '{}'::jsonb check (octet_length(body::text) <= 65536),
  status       text not null default 'pending'
               check (status in ('pending', 'running', 'done', 'cancelled', 'expired', 'rejected')),
  status_code  int,
  result       jsonb,
  created_at   timestamptz not null default now(),
  claimed_at   timestamptz,
  finished_at  timestamptz
);
create index hub_requests_pending_idx on public.hub_requests (created_at) where status = 'pending';
create index hub_requests_requested_by_idx on public.hub_requests (requested_by);

-- ------------------------------------------------------------------ access
alter table public.admin_profiles enable row level security;
alter table public.hub_status     enable row level security;
alter table public.hub_snapshots  enable row level security;
alter table public.tap_events     enable row level security;
alter table public.audit_events   enable row level security;
alter table public.hub_requests   enable row level security;

revoke all on public.admin_profiles, public.hub_status, public.hub_snapshots,
              public.tap_events, public.audit_events, public.hub_requests from anon, authenticated;
grant select on public.admin_profiles, public.hub_status, public.hub_snapshots,
                public.tap_events, public.audit_events, public.hub_requests to authenticated;
grant insert (method, path, body) on public.hub_requests to authenticated;
grant update (status) on public.hub_requests to authenticated;

create policy "own profile, or all for super admins" on public.admin_profiles
  for select to authenticated
  using (user_id = (select auth.uid()) or (select private.my_role()) = 'SUPER_ADMIN');

create policy "admins read hub status" on public.hub_status
  for select to authenticated using ((select private.my_role()) is not null);

create policy "admins read snapshots their role allows" on public.hub_snapshots
  for select to authenticated
  using (private.role_rank((select private.my_role())) >= private.role_rank(min_role));

create policy "admins read tap events" on public.tap_events
  for select to authenticated using ((select private.my_role()) is not null);

create policy "admins read audit events" on public.audit_events
  for select to authenticated using ((select private.my_role()) is not null);

create policy "requesters read their own requests" on public.hub_requests
  for select to authenticated using (requested_by = (select auth.uid()));

create policy "operators queue requests" on public.hub_requests
  for insert to authenticated
  with check (requested_by = (select auth.uid())
              and status = 'pending'
              and private.role_rank((select private.my_role())) >= 1);

create policy "requesters cancel their pending requests" on public.hub_requests
  for update to authenticated
  using (requested_by = (select auth.uid()) and status = 'pending')
  with check (requested_by = (select auth.uid()) and status = 'cancelled');

-- Realtime: dashboards follow hub_status (what changed) and their own requests.
alter publication supabase_realtime add table public.hub_status, public.hub_requests;
