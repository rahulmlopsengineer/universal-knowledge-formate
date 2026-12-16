begin;
select plan(8);

-- Fixtures run as the migration owner; the auth.users trigger also verifies bootstrap rows.
insert into auth.users (id, aud, role, email, encrypted_password, email_confirmed_at,
  raw_app_meta_data, raw_user_meta_data, created_at, updated_at)
values
  ('10000000-0000-4000-8000-000000000001','authenticated','authenticated','ukf-rls-a@example.test','',now(),'{}','{}',now(),now()),
  ('10000000-0000-4000-8000-000000000002','authenticated','authenticated','ukf-rls-b@example.test','',now(),'{}','{}',now(),now())
on conflict (id) do nothing;
update public.profiles set role='admin' where id='10000000-0000-4000-8000-000000000002';

select ok(not has_table_privilege('anon','public.user_packages','select'), 'anonymous role has no package metadata grant');
select ok(not has_table_privilege('authenticated','public.usage_records','insert'), 'authenticated role cannot insert quota ledger rows directly');
select ok(not has_column_privilege('authenticated','public.profiles','role','update'), 'authenticated role cannot change account roles');
select ok(not has_function_privilege('anon','private.is_admin_aal2()','execute'), 'anonymous role cannot call admin helper');

set local role authenticated;
select set_config('request.jwt.claims','{"sub":"10000000-0000-4000-8000-000000000001","role":"authenticated","aal":"aal1"}',true);
select is((select count(*) from public.profiles), 1::bigint, 'user can see only their own profile');
select is((select count(*) from public.subscriptions), 1::bigint, 'user can see only their own subscription');
select is((with changed as (update public.profiles set account_status='suspended' where id='10000000-0000-4000-8000-000000000001' returning 1) select count(*) from changed), 0::bigint, 'user cannot suspend their own account');
reset role;
set local role authenticated;
select set_config('request.jwt.claims','{"sub":"10000000-0000-4000-8000-000000000002","role":"authenticated","aal":"aal2"}',true);
select is((select count(*) from public.profiles), 2::bigint, 'aal2 administrator can see account profiles');
reset role;
select * from finish();
rollback;
