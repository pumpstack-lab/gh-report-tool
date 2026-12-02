-- 事業所からの申し送りのうち、短期入所の方（日報の名簿にいない人）の分。マハロの業務日報の短期入所の欄に出す。
-- 表を 1 つ足し、関数 handover_for_home の返り値に 'guests' を足す（ホーム 6 の時だけ中身が入る。今までの返り値は変えない）。
-- 非破壊・何度流しても同じ。戻す時は migrations/2026-12-01_handover_for_home_sheet.sql の関数を流し直す（表は残してよい）。
-- ⚠️ 本番に流すのは Getter 本体が、オーナーの GO の後。
begin;

create table if not exists handover_guest_notes (
  id          bigserial primary key,
  target_date date not null,
  facility    text not null check (facility in ('komorebi','respoir','btype','hana','komoan')),
  guest_name  text not null check (char_length(guest_name) between 1 and 40),   -- 紙に書かれた呼び方（名字など）
  body        text not null check (char_length(body) <= 4000),
  created_at  timestamptz not null default now(),
  unique (target_date, facility, guest_name)
);
alter table handover_guest_notes enable row level security;
revoke all on handover_guest_notes from anon, authenticated;

create or replace function handover_for_home(p_gh integer, p_date date) returns json
language plpgsql stable security definer set search_path = public, pg_temp as $$
declare
  out json;
  sheet json := '[]'::json;
  guests json := '[]'::json;
begin
  -- 匿名ログインには何も返さない（匿名も authenticated 役になるため）
  if coalesce((auth.jwt() ->> 'is_anonymous')::boolean, false) then
    return json_build_object('facilities', json_build_array(), 'notes', json_build_array(), 'fixed', json_build_array(), 'sheet', json_build_array(), 'guests', json_build_array());
  end if;
  with people as (
    select r.id from residents r where r.active and r.gh_num = p_gh
  ), facs as (
    select distinct m.facility from facility_members m join people p on p.id = m.resident_id where m.active
  ), near_days as (            -- 前の日と当日に送った分
    select d.* from handover_days d join facs f on f.facility = d.facility
    where d.target_date in (p_date - 1, p_date)
  ), last_day as (             -- 前の日に送っていない事業所の、その前の直近 1 回分
    select d.facility, max(d.target_date) as target_date
    from handover_days d join facs f on f.facility = d.facility
    where d.target_date < p_date - 1 and d.target_date >= p_date - 8
      and not exists (select 1 from handover_days x where x.facility = d.facility and x.target_date = p_date - 1)
    group by d.facility
  ), all_notes as (
    select n.* from handover_notes n join people p on p.id = n.resident_id
    where n.target_date in (p_date - 1, p_date)
    union all
    select n.* from handover_notes n join people p on p.id = n.resident_id
    join last_day l on l.facility = n.facility and l.target_date = n.target_date
  )
  select json_build_object(
    'facilities', coalesce((
      -- running＝この 8 日（当日を含む）に 1 回でも送った事業所。まだ始めていない事業所の「まだ」を出さないため
      select json_agg(json_build_object(
        'key', f.facility,
        'running', exists (select 1 from handover_days r where r.facility = f.facility
                           and r.target_date <= p_date and r.target_date >= p_date - 8),
        'days', coalesce((select json_agg(json_build_object('date', d.target_date, 'submitted_at', d.submitted_at,
                                   'updated_at', d.updated_at, 'reporter', d.reporter, 'notice', d.notice) order by d.target_date)
                          from near_days d where d.facility = f.facility), '[]'::json)) order by f.facility)
      from facs f), '[]'::json),
    'notes', coalesce((
      select json_agg(json_build_object('resident_id', n.resident_id, 'facility', n.facility, 'target_date', n.target_date,
                                        'body', n.body, 'updated_at', n.updated_at) order by n.target_date desc, n.facility)
      from all_notes n), '[]'::json),
    'fixed', coalesce((
      select json_agg(json_build_object('id', x.id, 'resident_id', x.resident_id, 'body', x.body, 'source', x.source,
                                        'start_date', x.start_date, 'until_date', x.until_date, 'created_by', x.created_by)
                      order by x.resident_id, x.start_date, x.id)
      from handover_fixed x join people p on p.id = x.resident_id
      where x.start_date <= p_date
        and (x.until_date is null or x.until_date >= p_date)
        and (x.ended_at is null or (x.ended_at at time zone 'Asia/Tokyo')::date > p_date)), '[]'::json)
  ) into out;
  -- ここまでは 2026-11-28 の定義のまま（1 字も変えていない）。
  -- 固定申し送り・看護からの申し送り（A3 の申し送り書と同じ中身）を足す。
  -- base＝ずっと出す文（その人・その欄の一番新しい版）／dated＝期間つき（指示 1 件ごとの一番新しい版で、消していない物）。
  -- 日報の日付は朝の日付なので、前の日まで有効だった分も出す（until_date >= p_date - 1）。
  -- ここが失敗しても、上の 事業所からの申し送り・期間つき固定 は今までどおり返す（sheet は空のまま）。
  begin
    select coalesce(json_agg(json_build_object('resident_id', s.resident_id, 'field', s.field, 'kind', s.kind, 'body', s.body,
                                               'start_date', s.start_date, 'until_date', s.until_date) order by s.resident_id, s.ord, s.first_id), '[]'::json)
    into sheet
    from (
      select c.resident_id, c.field, 'base'::text as kind, c.body, null::date as start_date, null::date as until_date, c.id as first_id, 0 as ord
      from home_sheet_cells c join residents r on r.id = c.resident_id and r.active and r.gh_num = p_gh
      where c.id = (select max(c2.id) from home_sheet_cells c2
                    where c2.resident_id = c.resident_id and c2.field = c.field and c2.day <= p_date)
        and c.body <> ''
      union all
      select i.resident_id, i.field, 'dated'::text, i.body, i.start_date, i.until_date,
             (select min(i3.id) from home_sheet_items i3 where i3.item_key = i.item_key), 1
      from home_sheet_items i join residents r on r.id = i.resident_id and r.active and r.gh_num = p_gh
      where i.id = (select max(i2.id) from home_sheet_items i2 where i2.item_key = i.item_key and i2.day <= p_date)
        and not i.deleted and i.body <> ''
        and i.start_date <= p_date and (i.until_date is null or i.until_date >= p_date - 1)
    ) s;
  exception when others then
    sheet := '[]'::json;
  end;
  -- 短期入所の方（日報の名簿にいない人）への申し送り。短期入所はマハロ（ホーム 6）だけなので、ホーム 6 の時だけ返す。
  -- 前の日と当日の分。ここが失敗しても、上までの分は今までどおり返す。
  if p_gh = 6 then
    begin
      select coalesce(json_agg(json_build_object('facility', g.facility, 'target_date', g.target_date, 'name', g.guest_name,
                                                 'body', g.body) order by g.target_date, g.facility, g.id), '[]'::json)
      into guests
      from handover_guest_notes g
      where g.target_date in (p_date - 1, p_date) and g.body <> '';
    exception when others then
      guests := '[]'::json;
    end;
  end if;
  return (out::jsonb || jsonb_build_object('sheet', sheet, 'guests', guests))::json;
end $$;
revoke all on function handover_for_home(integer, date) from public;
revoke all on function handover_for_home(integer, date) from anon;
grant execute on function handover_for_home(integer, date) to authenticated;

commit;
