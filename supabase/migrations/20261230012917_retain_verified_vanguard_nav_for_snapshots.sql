-- Use the newest dated, verified public Vanguard NAV for cloud valuations.
-- A daily fund price does not expire just because there have been no trading days.
create or replace function folioo_internal.valid_vanguard_nav(nav_text text, date_text text, valuation_day date)
returns jsonb language plpgsql immutable security invoker set search_path to ''
as $$
declare n numeric; dt date;
begin
 if nav_text is null or date_text is null or date_text !~ '^\d{4}-\d{2}-\d{2}$' or nav_text !~ '^[0-9]+(\.[0-9]+)?$' then return null;end if;
 begin n:=nav_text::numeric;dt:=date_text::date;exception when others then return null;end;
 if n<=0 or n>=100000 or dt>valuation_day or to_char(dt,'YYYY-MM-DD')<>date_text then return null;end if;
 return jsonb_build_object('isin','GB00BD3RZ582','currency','GBP','nav',n,'date',dt);
end $$;

create or replace function folioo_internal.latest_vanguard_quote(published jsonb, valuation_day date)
returns jsonb language plpgsql stable security invoker set search_path to ''
as $$
declare candidate jsonb; cached jsonb; c record;
begin
 if published->>'isin'='GB00BD3RZ582' and published->>'currency'='GBP' then
 candidate:=folioo_internal.valid_vanguard_nav(published->>'nav',published->>'date',valuation_day);end if;
 select nav_gbp,nav_date into c from public.folioo_vanguard_nav_cache where id=1;
 if found then cached:=folioo_internal.valid_vanguard_nav(c.nav_gbp::text,c.nav_date::text,valuation_day);end if;
 -- Cache contains the last verified upstream price even when its refresh status changes.
 if cached is not null and (candidate is null or cached->>'date'>=candidate->>'date') then return cached;end if;
 return candidate;
end $$;

create or replace function folioo_internal.vanguard_snapshot_price(quote jsonb, saved_nav text, saved_date text, valuation_day date)
returns numeric language plpgsql immutable security invoker set search_path to ''
as $$
declare own_quote jsonb; public_quote jsonb;
begin
 own_quote:=folioo_internal.valid_vanguard_nav(saved_nav,saved_date,valuation_day);
 if quote->>'isin'='GB00BD3RZ582' and quote->>'currency'='GBP' then
 public_quote:=folioo_internal.valid_vanguard_nav(quote->>'nav',quote->>'date',valuation_day);end if;
 -- A profile's newer saved price is used only for that profile, never for another account.
 if own_quote is not null and (public_quote is null or own_quote->>'date'>public_quote->>'date') then return (own_quote->>'nav')::numeric;end if;
 return (public_quote->>'nav')::numeric;
end $$;

revoke execute on function folioo_internal.valid_vanguard_nav(text,text,date) from public, anon, authenticated;
revoke execute on function folioo_internal.latest_vanguard_quote(jsonb,date) from public, anon, authenticated;
revoke execute on function folioo_internal.vanguard_snapshot_price(jsonb,text,text,date) from public, anon, authenticated;

CREATE OR REPLACE FUNCTION folioo_internal.record_intraday()
 RETURNS integer
 LANGUAGE plpgsql
 SET search_path TO ''
AS $function$
declare b timestamptz:=date_bin(interval '15 minutes',now(),'2000-01-01 UTC'::timestamptz);d date:=(now() at time zone 'Europe/London')::date; coins jsonb; fund jsonb; catalog jsonb; r record; a jsonb; vals jsonb; total numeric; v numeric; qty numeric; p numeric; ok boolean; n integer:=0;
begin
 select case when c.status_code=200 then c.content::jsonb end,case when f.status_code=200 then f.content::jsonb end,case when k.status_code=200 then k.content::jsonb end into coins,fund,catalog
 from folioo_internal.intraday_requests q left join net._http_response c on c.id=q.coin_request left join net._http_response f on f.id=q.fund_request left join net._http_response k on k.id=q.catalog_request where q.bucket=b;
 if not found then return 0;end if;
 fund:=folioo_internal.latest_vanguard_quote(fund,d);
 for r in select user_id,profile from public.folioo_profiles loop
 begin
 vals:='{}';total:=greatest(0,coalesce((r.profile->>'cash')::numeric,0));ok:=true;
 qty:=coalesce((r.profile->>'isaUnits')::numeric,0);
 if qty>0 then p:=folioo_internal.vanguard_snapshot_price(fund,r.profile->>'isaNav',r.profile->>'isaNavDate',d);if p is null then ok:=false;v:=0;else v:=qty*p;end if;
 else v:=greatest(0,coalesce((r.profile->>'isaValue')::numeric,0));end if;
 v:=v+greatest(0,coalesce((r.profile->>'isaCash')::numeric,0));
 if v>0 or r.profile->>'showIsa'='true' then vals:=vals||jsonb_build_object('isa',round(v,2));end if;total:=total+v;
 qty:=coalesce((r.profile->>'taoUnits')::numeric,0);
 if qty>0 then p:=folioo_internal.intraday_coin(coins,'bittensor');if p is null then ok:=false;else v:=qty*p;vals:=vals||jsonb_build_object('tao',round(v,2));total:=total+v;end if;
 elsif r.profile->>'showTao'='true' then vals:=vals||jsonb_build_object('tao',0);end if;
 for a in select value from jsonb_array_elements(coalesce(r.profile->'investments','[]'::jsonb)) loop
 qty:=coalesce((a->>'units')::numeric,0);if qty<0 then ok:=false;continue;end if;
 if qty=0 then vals:=vals||jsonb_build_object(a->>'id',0);continue;end if;
 p:=null;
 if coalesce(a->>'priceMode','auto')='manual' then p:=(a->>'manualPrice')::numeric;
 elsif a->>'coin' is not null then p:=folioo_internal.intraday_coin(coins,a->>'coin');
 elsif a->>'fundIsin'='GB00BD3RZ582' then p:=folioo_internal.vanguard_snapshot_price(fund,a->>'livePrice',a->>'quoteDate',d);
 elsif a->>'fundIsin' is not null then p:=folioo_internal.intraday_fund(a->>'fundIsin',fund,catalog,d);
 elsif a->>'stockTicker' is not null then
 -- Personal stock feed is device-only and daily delayed; never present it as a fresh stock tick.
 if a->>'quoteDate' is not null and (a->>'quoteDate')::timestamptz between now()-interval '7 days' and now() then p:=(a->>'livePrice')::numeric;end if;
 else p:=(a->>'manualPrice')::numeric;end if;
 if p is null or p<=0 then ok:=false;else v:=qty*p;vals:=vals||jsonb_build_object(a->>'id',round(v,2));total:=total+v;end if;
 end loop;
 if ok and total>=0 and (total>0 or exists(select 1 from public.folioo_daily x where x.user_id=r.user_id)) then
 insert into public.folioo_intraday(user_id,bucket,recorded_at,value,assets) values(r.user_id,b,now(),round(total,2),vals) on conflict(user_id,bucket) do nothing;n:=n+1;end if;
 exception when others then continue;end;
 end loop;
 delete from public.folioo_intraday where bucket<now()-interval '7 days';return n;
end $function$;

CREATE OR REPLACE FUNCTION folioo_internal.record_values()
 RETURNS integer
 LANGUAGE plpgsql
 SET search_path TO ''
AS $function$
declare d date := (now() at time zone 'Europe/London')::date; coins jsonb; fund jsonb; r record; a jsonb; values_json jsonb; total numeric; v numeric; qty numeric; p numeric; valid boolean; count_rows integer:=0; fund_day date;
begin
 select case when c.status_code=200 then c.content::jsonb end,case when f.status_code=200 then f.content::jsonb end into coins,fund
 from folioo_internal.quote_requests q left join net._http_response c on c.id=q.coin_request left join net._http_response f on f.id=q.fund_request where q.day=d;
 if fund->>'isin'='GB00BD3RZ582' and fund->>'currency'='GBP' then fund_day:=(fund->>'date')::date; else fund:=null; end if;
 perform folioo_internal.advance_isa_profiles(d,fund);
 -- Keep scheduled investment processing unchanged; only select the best valuation price.
 fund:=folioo_internal.latest_vanguard_quote(fund,d);
 for r in select user_id,profile from public.folioo_profiles loop
 begin
 total:=0; values_json:='{}'::jsonb; valid:=true;
 qty:=coalesce((r.profile->>'isaUnits')::numeric,0);
 if qty>0 then
   p:=folioo_internal.vanguard_snapshot_price(fund,r.profile->>'isaNav',r.profile->>'isaNavDate',d);
   if p is null then valid:=false; else v:=qty*p; values_json:=values_json||jsonb_build_object('isa',round(v,2));total:=total+v; end if;
 elsif coalesce((r.profile->>'isaValue')::numeric,0)>0 then v:=(r.profile->>'isaValue')::numeric;values_json:=values_json||jsonb_build_object('isa',round(v,2));total:=total+v; end if;
 v:=greatest(0,coalesce((r.profile->>'isaCash')::numeric,0));
 if v>0 then
   values_json:=values_json||jsonb_build_object('isa',round(coalesce((values_json->>'isa')::numeric,0)+v,2));
   total:=total+v;
 end if;
 qty:=coalesce((r.profile->>'taoUnits')::numeric,0);
 if qty>0 then
 p:=(coins->'bittensor'->>'gbp')::numeric;
 if p is null or p<=0 or coalesce((coins->'bittensor'->>'last_updated_at')::bigint,0)<extract(epoch from now()-interval '24 hours') then valid:=false;else v:=qty*p;values_json:=values_json||jsonb_build_object('tao',round(v,2));total:=total+v;end if;
 end if;
 total:=total+greatest(0,coalesce((r.profile->>'cash')::numeric,0));
 for a in select value from jsonb_array_elements(coalesce(r.profile->'investments','[]'::jsonb)) loop
 qty:=coalesce((a->>'units')::numeric,0);if qty<=0 then continue;end if;
 if a->>'coin' is not null and coalesce(a->>'priceMode','auto')<>'manual' then
 p:=(coins->(a->>'coin')->>'gbp')::numeric;
 if coalesce((coins->(a->>'coin')->>'last_updated_at')::bigint,0)<extract(epoch from now()-interval '24 hours') then p:=null;end if;
 elsif a->>'fundIsin'='GB00BD3RZ582' and coalesce(a->>'priceMode','auto')<>'manual' then
 p:=folioo_internal.vanguard_snapshot_price(fund,a->>'livePrice',a->>'quoteDate',d);
 elsif a->>'stockTicker' is not null and coalesce(a->>'priceMode','auto')<>'manual' then
 p:=(a->>'livePrice')::numeric;
 -- A stock quote can only be refreshed on the user's device. Do not write a new cloud snapshot from a stale weekday quote.
 if a->>'quoteDate' is null or (a->>'quoteDate')::timestamptz>now()+interval '5 minutes' or ((a->>'quoteDate')::timestamptz at time zone 'America/New_York')::date < ((now() at time zone 'America/New_York')::date - case extract(isodow from now() at time zone 'America/New_York') when 6 then 1 when 7 then 2 else 0 end) then p:=null;end if;
 else p:=(a->>'manualPrice')::numeric;end if;
 if p is null or p<=0 then valid:=false;else v:=qty*p;values_json:=values_json||jsonb_build_object(a->>'id',round(v,2));total:=total+v;end if;
 end loop;
 if valid and total>=0 then insert into public.folioo_daily(user_id,day,value,assets) values(r.user_id,d,round(total,2),values_json) on conflict(user_id,day) do nothing;count_rows:=count_rows+1;end if;
 exception when others then continue;
 end;
 end loop;
 return count_rows;
end $function$;
