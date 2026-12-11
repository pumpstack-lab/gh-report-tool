-- 睡眠記録（寝ていた時間の行）。設計: docs/superpowers/specs/2026-12-11-sleep-spans-design.md
-- reports.residents には入れない（本文の差分保存の CAS と競合するため・排便／入浴と同じ理由）。
-- report_date は日報の日付（＝朝の日付。前の晩に寝た時刻もこの日付に付ける）。時刻は 0 時からの分（10 分刻み）。
-- 1 人 1 日に何行でも（途中で起きた回数だけ行が増える）。並び順の列は持たない（画面が時刻順に並べる）。
-- 10/22 の sleep_records（1 人 1 日 1 行・0 件・画面は未公開）は使わない。ここでは触らない。
-- 非破壊・冪等。⚠️ 本番適用は Getter 本体が行う。

-- 欄を出す人の印。ログイン済みは読むだけ（入れる・外すのは Getter が DB で行う。誰を入れるかの文はこの置き場に書かない）。
create table if not exists sleep_log_residents (
  resident_id bigint primary key references residents(id),
  created_at  timestamptz not null default now()
);
alter table sleep_log_residents enable row level security;
drop policy if exists authenticated_read on sleep_log_residents;
create policy authenticated_read on sleep_log_residents for select to authenticated using (true);
revoke all on sleep_log_residents from anon;
revoke insert, update, delete, truncate on sleep_log_residents from authenticated;
grant select on sleep_log_residents to authenticated;

create table if not exists sleep_spans (
  id            bigserial primary key,
  gh_num        integer not null,
  report_date   date not null,
  resident_id   bigint not null references residents(id),
  resident_name text not null,                          -- 表示用の控え（排便と同じ）
  start_min     smallint check (start_min between 0 and 1430 and start_min % 10 = 0),   -- 何時から
  end_min       smallint check (end_min between 0 and 1430 and end_min % 10 = 0),       -- 何時まで
  wake_note     text check (wake_note is null or char_length(wake_note) between 1 and 100), -- 起きた理由・メモ
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  constraint sleep_spans_not_empty check (start_min is not null or end_min is not null or wake_note is not null),
  constraint sleep_spans_not_same_time check (start_min is null or end_min is null or start_min <> end_min)
);
create index if not exists sleep_spans_date_idx on sleep_spans (report_date, gh_num);
create index if not exists sleep_spans_resident_idx on sleep_spans (resident_id, report_date);
alter table sleep_spans enable row level security;
drop policy if exists authenticated_all on sleep_spans;
create policy authenticated_all on sleep_spans for all to authenticated using (true) with check (true);
revoke all on sleep_spans from anon;

-- ─── 適用後の確認（Getter 本体・本番） ───
--   適用の前：select to_regclass('public.sleep_spans'), to_regclass('public.sleep_log_residents'); が空であること
--   select tablename, policyname, cmd from pg_policies where tablename in ('sleep_spans','sleep_log_residents');
--     -- sleep_spans: authenticated_all（ALL）1 件／sleep_log_residents: authenticated_read（SELECT）1 件
--   ログインしていない鍵で読むと拒否・書くと拒否になること
--   ログイン済みの役で：開始だけ→終了つき（22:00〜1:30）→理由つき→消す が通ること／sleep_log_residents へは書けないこと
--   3 欄とも空・開始と終了が同じ・5 分刻み・理由 101 字 は拒否されること
--   もう一度流してエラーにならないこと（冪等）
