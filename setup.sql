-- 台股看盤:持股 / 自選股 / 到價提醒 資料表(在 Supabase 的 SQL Editor 貼上整段,按 Run)
-- 資料以「使用者名稱的雜湊」隔離:每個請求帶 x-owner 標頭,資料表只允許讀寫 owner 等於該標頭的列。
-- 這份可以重複執行,不會刪除既有資料。

create table if not exists pf_holdings (
  id bigint generated always as identity primary key,
  owner text not null default coalesce(nullif(current_setting('request.headers', true), '')::json->>'x-owner', ''),
  symbol text not null,
  shares numeric not null,
  cost numeric not null,
  note text default '',
  created_at timestamptz default now()
);

create table if not exists pf_watchlist (
  id bigint generated always as identity primary key,
  owner text not null default coalesce(nullif(current_setting('request.headers', true), '')::json->>'x-owner', ''),
  symbol text not null,
  created_at timestamptz default now(),
  unique (owner, symbol)
);

create table if not exists pf_alerts (
  id bigint generated always as identity primary key,
  owner text not null default coalesce(nullif(current_setting('request.headers', true), '')::json->>'x-owner', ''),
  symbol text not null,
  direction text not null check (direction in ('>=', '<=')),
  price numeric not null,
  note text default '',
  created_at timestamptz default now()
);

alter table pf_holdings  enable row level security;
alter table pf_watchlist enable row level security;
alter table pf_alerts    enable row level security;

drop policy if exists "owner rows" on pf_holdings;
drop policy if exists "owner rows" on pf_watchlist;
drop policy if exists "owner rows" on pf_alerts;

create policy "owner rows" on pf_holdings for all to anon, authenticated
  using (owner <> '' and owner = coalesce(nullif(current_setting('request.headers', true), '')::json->>'x-owner', ''))
  with check (owner <> '' and owner = coalesce(nullif(current_setting('request.headers', true), '')::json->>'x-owner', ''));

create policy "owner rows" on pf_watchlist for all to anon, authenticated
  using (owner <> '' and owner = coalesce(nullif(current_setting('request.headers', true), '')::json->>'x-owner', ''))
  with check (owner <> '' and owner = coalesce(nullif(current_setting('request.headers', true), '')::json->>'x-owner', ''));

create policy "owner rows" on pf_alerts for all to anon, authenticated
  using (owner <> '' and owner = coalesce(nullif(current_setting('request.headers', true), '')::json->>'x-owner', ''))
  with check (owner <> '' and owner = coalesce(nullif(current_setting('request.headers', true), '')::json->>'x-owner', ''));

grant select, insert, update, delete on pf_holdings, pf_watchlist, pf_alerts to anon, authenticated;
grant usage, select on all sequences in schema public to anon, authenticated;
