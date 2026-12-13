-- Row level security check for supabase/migrations, run by CI against a local
-- Supabase database (psql -v ON_ERROR_STOP=1). Everything is rolled back.
-- Each role signs in as a throwaway auth user and must see / do exactly what
-- the hosted dashboard design allows. Any mismatch raises and fails the job.
begin;

do $$
declare
  sa uuid := gen_random_uuid(); op uuid := gen_random_uuid(); vw uuid := gen_random_uuid();
  nobody uuid := gen_random_uuid(); n int; rid uuid;
begin
  insert into auth.users (id, email, aud, role, instance_id) values
    (sa, 'sa@ci.invalid', 'authenticated', 'authenticated', '00000000-0000-0000-0000-000000000000'),
    (op, 'op@ci.invalid', 'authenticated', 'authenticated', '00000000-0000-0000-0000-000000000000'),
    (vw, 'vw@ci.invalid', 'authenticated', 'authenticated', '00000000-0000-0000-0000-000000000000'),
    (nobody, 'no@ci.invalid', 'authenticated', 'authenticated', '00000000-0000-0000-0000-000000000000');
  insert into public.admin_profiles (user_id, email, role) values
    (sa, 'sa', 'SUPER_ADMIN'), (op, 'op', 'OPERATOR'), (vw, 'vw', 'VIEWER');
  insert into public.hub_status (id, seq) values (1, 0) on conflict (id) do nothing;
  insert into public.hub_snapshots (key, data, min_role, hash) values
    ('/ci/overview', '{}', 'VIEWER', 'h'), ('/ci/unknown-cards', '[]', 'OPERATOR', 'h'), ('/ci/users', '[]', 'SUPER_ADMIN', 'h');
  insert into public.tap_events (id, commit_seq, data) values ('ci-tap', 1, '{}');

  -- ---------------------------------------------------------------- viewer
  perform set_config('request.jwt.claims', json_build_object('sub', vw, 'role', 'authenticated')::text, true);
  execute 'set local role authenticated';
  select count(*) into n from public.hub_snapshots where key like '/ci/%';
  if n <> 1 then raise exception 'viewer should see 1 snapshot, saw %', n; end if;
  select count(*) into n from public.admin_profiles;
  if n <> 1 then raise exception 'viewer should see only own profile, saw %', n; end if;
  select count(*) into n from public.tap_events where id = 'ci-tap';
  if n <> 1 then raise exception 'viewer should read tap events'; end if;
  begin
    insert into public.hub_requests (method, path, body) values ('POST', '/students/x/checkout', '{}');
    raise exception 'viewer was allowed to queue a write';
  exception when insufficient_privilege or check_violation then null;
  end;
  execute 'reset role';

  -- ---------------------------------------------------------------- operator
  perform set_config('request.jwt.claims', json_build_object('sub', op, 'role', 'authenticated')::text, true);
  execute 'set local role authenticated';
  select count(*) into n from public.hub_snapshots where key like '/ci/%';
  if n <> 2 then raise exception 'operator should see 2 snapshots, saw %', n; end if;
  insert into public.hub_requests (method, path, body) values ('POST', '/students/x/checkout', '{"reason":"ci"}')
    returning id into rid;
  begin
    insert into public.hub_requests (method, path, body, status) values ('POST', '/x', '{}', 'done');
    raise exception 'operator could set status on insert';
  exception when insufficient_privilege then null;
  end;
  begin
    update public.hub_requests set result = '{}' where id = rid;
    raise exception 'operator could write a result';
  exception when insufficient_privilege then null;
  end;
  begin
    update public.hub_requests set status = 'done' where id = rid;
    raise exception 'operator could mark a request done';
  exception when check_violation or insufficient_privilege then null;
  end;
  update public.hub_requests set status = 'cancelled' where id = rid;
  get diagnostics n = row_count;
  if n <> 1 then raise exception 'operator could not cancel own pending request'; end if;
  begin
    insert into public.hub_requests (method, path, body) values ('POST', '/../users', '{}');
    raise exception 'path check accepted ..';
  exception when check_violation then null;
  end;
  execute 'reset role';

  -- ---------------------------------------------------------------- super admin
  perform set_config('request.jwt.claims', json_build_object('sub', sa, 'role', 'authenticated')::text, true);
  execute 'set local role authenticated';
  select count(*) into n from public.hub_requests where id = rid;
  if n <> 0 then raise exception 'super admin could see another admin''s request'; end if;
  select count(*) into n from public.hub_snapshots where key like '/ci/%';
  if n <> 3 then raise exception 'super admin should see 3 snapshots, saw %', n; end if;
  select count(*) into n from public.admin_profiles where email in ('sa', 'op', 'vw');
  if n <> 3 then raise exception 'super admin should see all profiles, saw %', n; end if;
  begin
    update public.admin_profiles set role = 'SUPER_ADMIN' where user_id = op;
    raise exception 'profiles were writable from the browser';
  exception when insufficient_privilege then null;
  end;
  execute 'reset role';

  -- ---------------------------------------------------------------- signed in, no profile
  perform set_config('request.jwt.claims', json_build_object('sub', nobody, 'role', 'authenticated')::text, true);
  execute 'set local role authenticated';
  select count(*) into n from public.hub_snapshots;
  if n <> 0 then raise exception 'user without a profile saw % snapshots', n; end if;
  select count(*) into n from public.tap_events;
  if n <> 0 then raise exception 'user without a profile saw tap events'; end if;
  select count(*) into n from public.hub_status;
  if n <> 0 then raise exception 'user without a profile saw hub status'; end if;
  execute 'reset role';

  -- ---------------------------------------------------------------- anonymous
  perform set_config('request.jwt.claims', '{"role":"anon"}', true);
  execute 'set local role anon';
  begin
    select count(*) into n from public.hub_snapshots;
    raise exception 'anon could read snapshots';
  exception when insufficient_privilege then null;
  end;
  execute 'reset role';

  raise notice 'RLS check passed';
end $$;

rollback;
