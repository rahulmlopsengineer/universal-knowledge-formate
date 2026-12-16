-- UKF account, entitlement and quota foundation. Local package bytes and SQLite remain local.
create schema if not exists private;
revoke all on schema private from public, anon, authenticated;

do $$ begin
  create type public.account_role as enum ('user', 'admin');
exception when duplicate_object then null; end $$;

do $$ begin
  create type public.account_status as enum ('active', 'suspended');
exception when duplicate_object then null; end $$;

do $$ begin
  create type public.quota_period as enum ('daily', 'monthly', 'none');
exception when duplicate_object then null; end $$;

do $$ begin
  create type public.usage_status as enum ('reserved', 'succeeded', 'failed', 'expired');
exception when duplicate_object then null; end $$;

create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  display_name text not null default '' check (char_length(display_name) <= 100),
  role public.account_role not null default 'user',
  account_status public.account_status not null default 'active',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.plans (
  plan_key text primary key check (plan_key in ('guest','free','premium')),
  display_name text not null,
  active boolean not null default true,
  sort_order smallint not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.features (
  feature_key text primary key check (feature_key ~ '^[a-z][a-z0-9_]{1,63}$'),
  display_name text not null,
  description text not null default '',
  implemented boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.plan_features (
  plan_key text not null references public.plans(plan_key) on delete cascade,
  feature_key text not null references public.features(feature_key) on delete cascade,
  enabled boolean not null default false,
  quota_limit bigint check (quota_limit is null or quota_limit >= 0),
  quota_period public.quota_period not null default 'none',
  max_file_bytes bigint check (max_file_bytes is null or max_file_bytes >= 0),
  max_storage_bytes bigint check (max_storage_bytes is null or max_storage_bytes >= 0),
  config jsonb not null default '{}'::jsonb check (jsonb_typeof(config) = 'object'),
  updated_at timestamptz not null default now(),
  primary key (plan_key, feature_key)
);

create table if not exists public.subscriptions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  plan_key text not null references public.plans(plan_key),
  status text not null check (status in ('active','trialing','past_due','canceled','expired')),
  starts_at timestamptz not null default now(),
  ends_at timestamptz,
  billing_provider text check (billing_provider is null or billing_provider in ('stripe','admin')),
  provider_subscription_id text,
  granted_by uuid references auth.users(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  check (ends_at is null or ends_at > starts_at),
  unique (billing_provider, provider_subscription_id)
);
create index if not exists subscriptions_user_active_idx on public.subscriptions(user_id, starts_at desc) where status in ('active','trialing');

create table if not exists public.usage_periods (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  feature_key text not null references public.features(feature_key),
  period_start date not null,
  used bigint not null default 0 check (used >= 0),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (user_id, feature_key, period_start)
);
create index if not exists usage_periods_user_period_idx on public.usage_periods(user_id, period_start desc);

create table if not exists public.usage_records (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  feature_key text not null references public.features(feature_key),
  idempotency_key uuid not null,
  amount bigint not null check (amount > 0),
  resource_bytes bigint not null default 0 check (resource_bytes >= 0),
  period_start date not null,
  status public.usage_status not null default 'reserved',
  safe_metadata jsonb not null default '{}'::jsonb check (jsonb_typeof(safe_metadata) = 'object'),
  created_at timestamptz not null default now(),
  completed_at timestamptz,
  unique (user_id, idempotency_key)
);
create index if not exists usage_records_user_created_idx on public.usage_records(user_id, created_at desc);
create index if not exists usage_records_feature_period_idx on public.usage_records(user_id, feature_key, period_start);

create table if not exists public.user_settings (
  user_id uuid primary key references auth.users(id) on delete cascade,
  processing_mode text not null default 'lightweight' check (processing_mode in ('lightweight','semantic')),
  analytics_opt_in boolean not null default false,
  updated_at timestamptz not null default now()
);

-- Metadata only. Local .ukf bytes, document text, and SQLite indexes are never uploaded here.
create table if not exists public.user_packages (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  local_package_id text not null check (local_package_id ~ '^[a-f0-9]{32}$'),
  title text not null default '' check (char_length(title) <= 160),
  package_size bigint not null default 0 check (package_size >= 0),
  document_count integer not null default 0 check (document_count >= 0),
  chunk_count integer not null default 0 check (chunk_count >= 0),
  validation_status text not null check (validation_status in ('valid','invalid','unknown')),
  storage_backend text not null default 'local' check (storage_backend = 'local'),
  created_at timestamptz not null default now(),
  unique (user_id, local_package_id)
);
create index if not exists user_packages_user_created_idx on public.user_packages(user_id, created_at desc);

create table if not exists public.security_events (
  id uuid primary key default gen_random_uuid(),
  actor_user_id uuid references auth.users(id) on delete set null,
  event_code text not null check (event_code ~ '^[a-z][a-z0-9_]{1,63}$'),
  target_type text not null default 'account',
  target_id text,
  request_id text,
  safe_metadata jsonb not null default '{}'::jsonb check (jsonb_typeof(safe_metadata) = 'object'),
  created_at timestamptz not null default now()
);
create index if not exists security_events_created_idx on public.security_events(created_at desc);

create or replace function private.touch_updated_at()
returns trigger language plpgsql set search_path = '' as $$
begin new.updated_at := now(); return new; end;
$$;
revoke all on function private.touch_updated_at() from public, anon, authenticated;

do $$ declare t text; begin
  foreach t in array array['profiles','plans','features','plan_features','subscriptions','usage_periods','user_settings'] loop
    execute format('drop trigger if exists touch_updated_at on public.%I', t);
    execute format('create trigger touch_updated_at before update on public.%I for each row execute function private.touch_updated_at()', t);
  end loop;
end $$;

create or replace function private.is_admin_aal2()
returns boolean language sql stable security definer set search_path = '' as $$
  select coalesce((select auth.jwt()->>'aal') = 'aal2', false)
     and exists (select 1 from public.profiles p where p.id = (select auth.uid()) and p.role = 'admin' and p.account_status = 'active');
$$;
revoke all on function private.is_admin_aal2() from public, anon, authenticated;
grant usage on schema private to authenticated;
grant execute on function private.is_admin_aal2() to authenticated;

do $$ begin
  insert into public.plans(plan_key, display_name, active, sort_order) values
    ('guest','Guest',true,0), ('free','Free',true,1), ('premium','Premium',false,2)
  on conflict (plan_key) do nothing;
  insert into public.features(feature_key, display_name, description, implemented) values
    ('pdf_compression','PDF compression','Reduce PDF file size.',false),
    ('pdf_conversion','PDF conversion','Convert supported document formats locally.',true),
    ('document_comparison','Document comparison','Compare text and detectable structure.',true),
    ('ukf_generation','UKF generation','Create a validated local UKF package.',true),
    ('semantic_search','Semantic search','Use locally generated semantic indexes.',true),
    ('local_ai','Local AI model management','Download, use and remove the pinned local model.',true),
    ('cloud_storage','Cloud storage','Store package bytes in managed cloud storage.',false),
    ('advanced_conversion','Advanced conversion options','Use advanced conversion controls.',true),
    ('advanced_search','Advanced retrieval options','Use hybrid and filtered local retrieval.',true)
  on conflict (feature_key) do nothing;
  insert into public.plan_features(plan_key,feature_key,enabled,quota_limit,quota_period,max_file_bytes,max_storage_bytes) values
    ('guest','pdf_compression',false,3,'daily',10485760,0),
    ('guest','pdf_conversion',true,3,'daily',10485760,0),
    ('guest','document_comparison',false,0,'daily',10485760,0),
    ('guest','ukf_generation',false,0,'monthly',10485760,0),
    ('guest','semantic_search',false,0,'daily',10485760,0),
    ('guest','local_ai',false,0,'none',10485760,0),
    ('guest','cloud_storage',false,0,'none',10485760,0),
    ('guest','advanced_conversion',false,0,'none',10485760,0),
    ('guest','advanced_search',false,0,'none',10485760,0),
    ('free','pdf_compression',false,10,'daily',26214400,104857600),
    ('free','pdf_conversion',true,30,'daily',26214400,104857600),
    ('free','document_comparison',true,10,'daily',26214400,104857600),
    ('free','ukf_generation',true,5,'monthly',26214400,104857600),
    ('free','semantic_search',true,100,'daily',26214400,104857600),
    ('free','local_ai',true,null,'none',26214400,104857600),
    ('free','cloud_storage',false,0,'none',26214400,104857600),
    ('free','advanced_conversion',false,0,'none',26214400,104857600),
    ('free','advanced_search',true,100,'daily',26214400,104857600),
    ('premium','pdf_compression',false,100,'daily',104857600,5368709120),
    ('premium','pdf_conversion',false,100,'daily',104857600,5368709120),
    ('premium','document_comparison',false,100,'daily',104857600,5368709120),
    ('premium','ukf_generation',false,100,'monthly',104857600,5368709120),
    ('premium','semantic_search',false,10000,'daily',104857600,5368709120),
    ('premium','local_ai',false,null,'none',104857600,5368709120),
    ('premium','cloud_storage',false,0,'none',104857600,5368709120),
    ('premium','advanced_conversion',false,100,'daily',104857600,5368709120),
    ('premium','advanced_search',false,10000,'daily',104857600,5368709120)
  on conflict (plan_key,feature_key) do nothing;
end $$;

create or replace function private.handle_new_user()
returns trigger language plpgsql security definer set search_path = '' as $$
begin
  insert into public.profiles(id, display_name) values
    (new.id, left(coalesce(new.raw_user_meta_data->>'display_name',''),100)) on conflict (id) do nothing;
  insert into public.user_settings(user_id) values (new.id) on conflict (user_id) do nothing;
  insert into public.subscriptions(user_id,plan_key,status) values (new.id,'free','active')
    on conflict do nothing;
  return new;
end;
$$;
revoke all on function private.handle_new_user() from public, anon, authenticated;
drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created after insert on auth.users for each row execute function private.handle_new_user();

create or replace function public.get_user_entitlements()
returns jsonb language plpgsql stable security definer set search_path = '' as $$
declare uid uuid := (select auth.uid()); chosen_plan text; plan_name text; result jsonb;
begin
  if uid is null then chosen_plan := 'guest';
  else
    if exists(select 1 from public.profiles p where p.id=uid and p.account_status='suspended') then
      raise exception 'account_suspended' using errcode='42501';
    end if;
    select s.plan_key into chosen_plan from public.subscriptions s join public.plans p on p.plan_key=s.plan_key
      where s.user_id=uid and s.status in ('active','trialing') and p.active
        and s.starts_at <= now() and (s.ends_at is null or s.ends_at > now())
      order by case s.plan_key when 'premium' then 0 when 'free' then 1 else 2 end, s.starts_at desc limit 1;
    chosen_plan := coalesce(chosen_plan,'free');
  end if;
  select p.display_name into plan_name from public.plans p where p.plan_key=chosen_plan;
  select coalesce(jsonb_object_agg(pf.feature_key,jsonb_build_object(
      'enabled',pf.enabled and f.implemented,
      'limit',pf.quota_limit,
      'period',pf.quota_period,
      'max_file_bytes',pf.max_file_bytes,
      'max_storage_bytes',pf.max_storage_bytes,
      'implemented',f.implemented,
      'used',case when uid is null then 0 else coalesce(u.used,0) end,
      'remaining',case when pf.quota_limit is null then null else greatest(0,pf.quota_limit-coalesce(u.used,0)) end
    )), '{}'::jsonb) into result
    from public.plan_features pf join public.features f using(feature_key)
    left join public.usage_periods u on uid is not null and u.user_id=uid and u.feature_key=pf.feature_key
      and u.period_start=case pf.quota_period when 'daily' then current_date when 'monthly' then date_trunc('month',now())::date else date '1970-01-01' end
    where pf.plan_key=chosen_plan;
  return jsonb_build_object('plan_key',chosen_plan,'plan_name',plan_name,'features',result);
end;
$$;

create or replace function public.reserve_feature_usage(p_feature_key text, p_amount bigint, p_idempotency_key uuid, p_resource_bytes bigint default 0)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare uid uuid := (select auth.uid()); pf public.plan_features%rowtype; chosen_plan text; period_day date; usage_id uuid; used_total bigint; current_status public.usage_status;
begin
  if uid is null then raise exception 'authentication_required' using errcode='42501'; end if;
  if p_amount is null or p_amount < 1 or p_amount > 10000 or p_resource_bytes < 0 then
    raise exception 'invalid_usage_amount' using errcode='22023';
  end if;
  if not exists(select 1 from public.profiles p where p.id=uid and p.account_status='active') then
    raise exception 'account_not_active' using errcode='42501';
  end if;
  select s.plan_key into chosen_plan from public.subscriptions s join public.plans p on p.plan_key=s.plan_key
    where s.user_id=uid and s.status in ('active','trialing') and p.active
      and s.starts_at <= now() and (s.ends_at is null or s.ends_at > now())
    order by case s.plan_key when 'premium' then 0 else 1 end, s.starts_at desc limit 1;
  chosen_plan := coalesce(chosen_plan,'free');
  select * into pf from public.plan_features where plan_key=chosen_plan and feature_key=p_feature_key;
  if not found or not pf.enabled or not exists(select 1 from public.features f where f.feature_key=p_feature_key and f.implemented) then
    raise exception 'feature_not_available' using errcode='42501';
  end if;
  if pf.max_file_bytes is not null and p_resource_bytes > pf.max_file_bytes then
    raise exception 'file_size_limit_exceeded' using errcode='22023';
  end if;
  period_day := case pf.quota_period when 'daily' then current_date when 'monthly' then date_trunc('month',now())::date else date '1970-01-01' end;
  insert into public.usage_records(user_id,feature_key,idempotency_key,amount,resource_bytes,period_start)
    values(uid,p_feature_key,p_idempotency_key,p_amount,p_resource_bytes,period_day)
    on conflict (user_id,idempotency_key) do nothing returning id into usage_id;
  if usage_id is null then
    select id,status into usage_id,current_status from public.usage_records where user_id=uid and idempotency_key=p_idempotency_key;
    if not exists(select 1 from public.usage_records where id=usage_id and feature_key=p_feature_key and amount=p_amount and resource_bytes=p_resource_bytes) then
      raise exception 'idempotency_key_reused_with_different_request' using errcode='23505';
    end if;
    if current_status in ('failed','expired') then raise exception 'idempotency_key_already_finalized' using errcode='23505'; end if;
    return jsonb_build_object('reservation_id',usage_id,'status',current_status,'replayed',true);
  end if;
  if pf.quota_limit is null then
    insert into public.usage_periods(user_id,feature_key,period_start,used) values(uid,p_feature_key,period_day,p_amount)
      on conflict(user_id,feature_key,period_start) do update set used=public.usage_periods.used+excluded.used,updated_at=now();
  else
    insert into public.usage_periods(user_id,feature_key,period_start,used) values(uid,p_feature_key,period_day,p_amount)
      on conflict(user_id,feature_key,period_start) do update set used=public.usage_periods.used+excluded.used,updated_at=now()
      where public.usage_periods.used+excluded.used <= pf.quota_limit
      returning used into used_total;
    if not found then raise exception 'quota_exceeded' using errcode='P0001'; end if;
  end if;
  return jsonb_build_object('reservation_id',usage_id,'status','reserved','replayed',false);
end;
$$;

create or replace function public.finalize_feature_usage(p_reservation_id uuid)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare uid uuid := (select auth.uid()); usage public.usage_records%rowtype;
begin
  if uid is null then raise exception 'authentication_required' using errcode='42501'; end if;
  select * into usage from public.usage_records where id=p_reservation_id and user_id=uid for update;
  if not found then raise exception 'reservation_not_found' using errcode='P0002'; end if;
  if usage.status <> 'reserved' then return jsonb_build_object('reservation_id',usage.id,'status',usage.status,'replayed',true); end if;
  update public.usage_records set status='succeeded',completed_at=now() where id=usage.id;
  return jsonb_build_object('reservation_id',usage.id,'status','succeeded','replayed',false);
end;
$$;

create or replace function public.admin_dashboard_summary()
returns jsonb language plpgsql stable security definer set search_path = '' as $$
begin
  if not coalesce(private.is_admin_aal2(),false) then raise exception 'admin_mfa_required' using errcode='42501'; end if;
  return jsonb_build_object(
    'users',(select count(*) from public.profiles),
    'active_users',(select count(*) from public.profiles where account_status='active'),
    'active_subscriptions',(select count(*) from public.subscriptions where status in ('active','trialing')),
    'packages',(select count(*) from public.user_packages),
    'usage_today',(select coalesce(sum(amount),0) from public.usage_records where status='succeeded' and created_at >= date_trunc('day',now()))
  );
end;
$$;

revoke all on function public.get_user_entitlements() from public;
revoke all on function public.reserve_feature_usage(text,bigint,uuid,bigint) from public, anon;
revoke all on function public.finalize_feature_usage(uuid) from public, anon;
revoke all on function public.admin_dashboard_summary() from public, anon;
grant execute on function public.get_user_entitlements() to anon, authenticated;
grant execute on function public.reserve_feature_usage(text,bigint,uuid,bigint) to authenticated;
grant execute on function public.finalize_feature_usage(uuid) to authenticated;
grant execute on function public.admin_dashboard_summary() to authenticated;

alter table public.profiles enable row level security;
alter table public.plans enable row level security;
alter table public.features enable row level security;
alter table public.plan_features enable row level security;
alter table public.subscriptions enable row level security;
alter table public.usage_periods enable row level security;
alter table public.usage_records enable row level security;
alter table public.user_settings enable row level security;
alter table public.user_packages enable row level security;
alter table public.security_events enable row level security;

revoke all on public.profiles,public.plans,public.features,public.plan_features,public.subscriptions,public.usage_periods,public.usage_records,public.user_settings,public.user_packages,public.security_events from anon,authenticated;
grant select on public.profiles to authenticated;
grant update(display_name,account_status) on public.profiles to authenticated;
grant select on public.plans,public.features,public.plan_features to anon,authenticated;
grant update(display_name,active,sort_order) on public.plans to authenticated;
grant update(display_name,description,implemented) on public.features to authenticated;
grant update(enabled,quota_limit,quota_period,max_file_bytes,max_storage_bytes,config) on public.plan_features to authenticated;
grant select on public.subscriptions,public.usage_periods,public.usage_records to authenticated;
grant update(plan_key,status,starts_at,ends_at,billing_provider,provider_subscription_id,granted_by) on public.subscriptions to authenticated;
grant select,update( processing_mode, analytics_opt_in) on public.user_settings to authenticated;
grant insert,select,delete on public.user_packages to authenticated;
grant update(title,package_size,document_count,chunk_count,validation_status) on public.user_packages to authenticated;
grant select on public.security_events to authenticated;

create policy profiles_read_self on public.profiles for select to authenticated using ((select auth.uid())=id or (select private.is_admin_aal2()));
create policy profiles_update_self on public.profiles for update to authenticated using ((select auth.uid())=id and role='user' and account_status='active') with check ((select auth.uid())=id and role='user' and account_status='active');
create policy plans_read_active on public.plans for select to anon,authenticated using (active or plan_key in ('guest','free'));
create policy plans_read_admin on public.plans for select to authenticated using ((select private.is_admin_aal2()));
create policy plans_admin_update on public.plans for update to authenticated using ((select private.is_admin_aal2())) with check ((select private.is_admin_aal2()));
create policy features_read on public.features for select to anon,authenticated using (true);
create policy features_admin_update on public.features for update to authenticated using ((select private.is_admin_aal2())) with check ((select private.is_admin_aal2()));
create policy plan_features_read on public.plan_features for select to anon,authenticated using (exists(select 1 from public.plans p where p.plan_key=plan_features.plan_key and (p.active or p.plan_key in ('guest','free'))));
create policy plan_features_admin_read on public.plan_features for select to authenticated using ((select private.is_admin_aal2()));
create policy plan_features_admin_update on public.plan_features for update to authenticated using ((select private.is_admin_aal2())) with check ((select private.is_admin_aal2()));
create policy subscriptions_read_self on public.subscriptions for select to authenticated using (user_id=(select auth.uid()) or (select private.is_admin_aal2()));
create policy subscriptions_admin_update on public.subscriptions for update to authenticated using ((select private.is_admin_aal2())) with check ((select private.is_admin_aal2()));
create policy profiles_admin_update_status on public.profiles for update to authenticated using ((select private.is_admin_aal2()) and id <> (select auth.uid())) with check ((select private.is_admin_aal2()) and id <> (select auth.uid()));
create policy usage_periods_read_self on public.usage_periods for select to authenticated using (user_id=(select auth.uid()) or (select private.is_admin_aal2()));
create policy usage_records_read_self on public.usage_records for select to authenticated using (user_id=(select auth.uid()) or (select private.is_admin_aal2()));
create policy user_settings_read_self on public.user_settings for select to authenticated using (user_id=(select auth.uid()));
create policy user_settings_update_self on public.user_settings for update to authenticated using (user_id=(select auth.uid())) with check (user_id=(select auth.uid()));
create policy user_packages_read_self on public.user_packages for select to authenticated using (user_id=(select auth.uid()));
create policy user_packages_insert_self on public.user_packages for insert to authenticated with check (user_id=(select auth.uid()));
create policy user_packages_update_self on public.user_packages for update to authenticated using (user_id=(select auth.uid())) with check (user_id=(select auth.uid()));
create policy user_packages_delete_self on public.user_packages for delete to authenticated using (user_id=(select auth.uid()));
create policy security_events_read_admin on public.security_events for select to authenticated using ((select private.is_admin_aal2()));

-- This migration never allows client writes to role, plan, subscription, usage counters, or security events.
