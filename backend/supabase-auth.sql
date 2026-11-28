create table if not exists public.user_profiles (
    user_id uuid primary key references auth.users (id) on delete cascade,
    email text not null,
    portal_role text not null constraint user_profiles_portal_role_check check (portal_role in ('emt', 'er')),
    status text not null constraint user_profiles_status_check check (status in ('approved', 'pending'))
);

do $$
begin
    if not exists (
        select 1 from pg_constraint
        where conrelid = 'public.user_profiles'::regclass
          and conname = 'user_profiles_auth_user_fk'
    ) then
        alter table public.user_profiles
            add constraint user_profiles_auth_user_fk
            foreign key (user_id) references auth.users (id) on delete cascade;
    end if;
    if not exists (
        select 1 from pg_constraint
        where conrelid = 'public.user_profiles'::regclass
          and conname = 'user_profiles_portal_role_check'
    ) then
        alter table public.user_profiles
            add constraint user_profiles_portal_role_check
            check (portal_role in ('emt', 'er'));
    end if;
    if not exists (
        select 1 from pg_constraint
        where conrelid = 'public.user_profiles'::regclass
          and conname = 'user_profiles_status_check'
    ) then
        alter table public.user_profiles
            add constraint user_profiles_status_check
            check (status in ('approved', 'pending'));
    end if;
end;
$$;

alter table public.user_profiles enable row level security;

create or replace function public.handle_new_auth_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
    requested_role text;
begin
    requested_role := new.raw_user_meta_data ->> 'portal_role';
    if requested_role is null or requested_role not in ('emt', 'er') then
        requested_role := 'er';
    end if;

    insert into public.user_profiles (user_id, email, portal_role, status)
    values (
        new.id,
        new.email,
        requested_role,
        case when requested_role = 'emt' then 'approved' else 'pending' end
    );
    return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
    after insert on auth.users
    for each row execute procedure public.handle_new_auth_user();

create or replace function public.sync_auth_user_email()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
    update public.user_profiles
    set email = new.email
    where user_id = new.id;
    return new;
end;
$$;

drop trigger if exists on_auth_user_email_updated on auth.users;
create trigger on_auth_user_email_updated
    after update of email on auth.users
    for each row execute procedure public.sync_auth_user_email();

insert into public.user_profiles (user_id, email, portal_role, status)
select u.id, u.email, 'er', 'pending'
from auth.users as u
left join public.user_profiles as p on p.user_id = u.id
where p.user_id is null
  and u.raw_user_meta_data ->> 'portal_role' = 'er'
on conflict (user_id) do nothing;
