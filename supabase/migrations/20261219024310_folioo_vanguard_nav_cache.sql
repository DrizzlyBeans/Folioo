create table public.folioo_vanguard_nav_cache (
  id smallint primary key check (id = 1),
  nav_gbp numeric not null check (nav_gbp > 0 and nav_gbp < 100000),
  nav_date date not null,
  next_check timestamptz not null default now(),
  checked_at timestamptz,
  status text not null default 'seeded' check (status in ('seeded','checking','verified','unavailable','blocked'))
);
alter table public.folioo_vanguard_nav_cache enable row level security;
revoke all on public.folioo_vanguard_nav_cache from public, anon, authenticated;
grant select, update on public.folioo_vanguard_nav_cache to service_role;
insert into public.folioo_vanguard_nav_cache (id,nav_gbp,nav_date) values (1,288.6585,'2026-12-18');
