const test = require('node:test');
const assert = require('node:assert/strict');
const H = require('./handover_view.js');

// 日報の日付は 11/28（土）。この日報が指すのは 11/27（金）の夕方〜11/28 の朝＝主に出すのは 11/27 の日中の申し送り
const D = '2026-11-28', Y = '2026-11-27';
const day = (date, at, more) => Object.assign({ date, submitted_at: at, updated_at: at, reporter: '報告者A', notice: '' }, more || {});
const data = {
  facilities: [
    { key: 'respoir', running: true, days: [] },
    { key: 'komoan', running: true, days: [day(Y, '2026-11-27T07:12:00+00:00', { notice: '明日は早く送ります', updated_at: '2026-11-27T09:02:00+00:00' })] },
    { key: 'btype', running: true, days: [day(Y, '2026-11-27T16:05:00+09:00', { notice: '  ' }), day(D, '2026-11-28T15:40:00+09:00', { notice: '当日の連絡', reporter: '報告者B' })] },
    { key: 'hana', running: false, days: [] },
  ],
  notes: [
    { resident_id: 1, facility: 'komoan', target_date: Y, body: '前の日の文', updated_at: '2026-11-27T09:02:00+00:00' },
    { resident_id: 1, facility: 'btype', target_date: D, body: '当日の夕方に届いた文', updated_at: '2026-11-28T06:40:00+00:00' },
    { resident_id: 2, facility: 'respoir', target_date: '2026-11-25', body: '前回だけ', updated_at: '2026-11-25T07:00:00+00:00' },
    { resident_id: 3, facility: 'btype', target_date: Y, body: '   ', updated_at: null },
  ],
  fixed: [
    { id: 9, resident_id: 2, body: '薬の確認', source: 'gh', start_date: '2026-11-20', until_date: D, created_by: '入れた人' },
    { id: 8, resident_id: 1, body: '綿棒は使わない', source: 'komoan', start_date: '2026-11-01', until_date: null, created_by: '' },
    { id: 7, resident_id: 1, body: '来週まで', source: 'respoir', start_date: '2026-11-01', until_date: '2026-12-03', created_by: 'x' },
  ],
};

test('timeLabel: 日本時間の時刻にする', () => {
  assert.equal(H.timeLabel('2026-11-28T07:12:00+00:00'), '16:12');
  assert.equal(H.timeLabel('2026-11-28T16:05:00+09:00'), '16:05');
  assert.equal(H.timeLabel('2026-11-28T15:30:00Z'), '0:30');
  assert.equal(H.timeLabel(null), '');
  assert.equal(H.timeLabel('こわれた値'), '');
});

test('shiftDay・dayLabel: 月またぎ・年またぎ・曜日', () => {
  assert.equal(H.shiftDay('2026-12-01', -1), '2026-11-30');
  assert.equal(H.shiftDay('2027-01-01', -1), '2026-12-31');
  assert.equal(H.shiftDay('2026-03-01', -1), '2026-02-28');
  assert.equal(H.dayLabel('2026-11-27'), '11/27（金）');
  assert.equal(H.dayLabel('こわれた値'), '');
});

test('build: 主に出すのは日報の前の日。帯はその日の「届いた／まだ」を決まった順で', () => {
  const v = H.build(data, D);
  assert.equal(v.mainDate, Y);
  assert.equal(v.mainLabel, '11/27（金）');
  assert.deepEqual(v.status.map(s => s.text), ['レスポアール まだ', 'B型 16:05 届いた', 'こも庵 16:12 届いた（18:02 に直し）']);
  assert.equal(v.quiet, false);
});

test('build: 始めていない事業所（running=false）の「まだ」は出さない', () => {
  const v = H.build(data, D);
  assert.equal(v.status.some(s => s.key === 'hana'), false);
});

test('build: 前の日にどこも送っていなければ quiet（休みの日に「まだ」を並べない）', () => {
  const v = H.build({ facilities: [{ key: 'komoan', running: true, days: [] }, { key: 'btype', running: true, days: [] }], notes: [], fixed: [] }, D);
  assert.equal(v.quiet, true);
  assert.deepEqual(v.status.map(s => s.sent), [false, false]);
});

test('build: 日報と同じ日付に届いた分は別に知らせる', () => {
  const v = H.build(data, D);
  assert.deepEqual(v.extra, ['B型 15:40 届いた']);
});

test('build: 全体連絡は届いていて中身のあるものだけ・日付つき', () => {
  const v = H.build(data, D);
  assert.deepEqual(v.notices, [
    { name: 'こも庵', day: '11/27（金）', body: '明日は早く送ります', reporter: '報告者A' },
    { name: 'B型', day: '11/28（土）', body: '当日の連絡', reporter: '報告者B' },
  ]);
});

test('build: 前の日と当日の分は開いて出す・それより前は「前回」・空の文は出さない', () => {
  const v = H.build(data, D);
  assert.deepEqual(v.byResident['1'].main, [
    { name: 'こも庵', day: '11/27（金）', body: '前の日の文', time: '18:02' },
    { name: 'B型', day: '11/28（土）', body: '当日の夕方に届いた文', time: '15:40' },
  ]);
  assert.deepEqual(v.byResident['1'].prev, []);
  assert.deepEqual(v.byResident['2'].main, []);
  assert.deepEqual(v.byResident['2'].prev, [{ name: 'レスポアール', day: '11/25（水）', body: '前回だけ', time: '16:00' }]);
  assert.equal(v.byResident['3'], undefined);
  assert.deepEqual(v.markIds, ['1']);
});

test('build: 固定は出どころ・期限・入れた人。最終日は「今日まで」', () => {
  const v = H.build(data, D);
  assert.deepEqual(v.byResident['2'].fixed, [{ id: 9, body: '薬の確認', meta: 'グループホーム・今日まで・入れた人：入れた人', lastDay: true }]);
  assert.deepEqual(v.byResident['1'].fixed.map(f => f.meta), ['こも庵・期限なし', 'レスポアール・12/3 まで・入れた人：x']);
  assert.deepEqual(v.fixedIds.sort(), ['1', '2']);
});

test('build: 文は加工しない（仕込み文もそのままの文字で返す）', () => {
  const evil = '<img src=x onerror="alert(1)">';
  const v = H.build({ facilities: [{ key: 'komoan', running: true, days: [day(Y, '2026-11-27T07:00:00Z', { notice: evil, reporter: evil })] }],
    notes: [{ resident_id: 5, facility: 'komoan', target_date: Y, body: evil, updated_at: null }],
    fixed: [{ id: 1, resident_id: 5, body: evil, source: 'gh', until_date: null, created_by: evil }] }, D);
  assert.equal(v.notices[0].body, evil);
  assert.equal(v.byResident['5'].main[0].body, evil);
  assert.equal(v.byResident['5'].fixed[0].body, evil);
});

test('build: 空・こわれた返り値でも落ちない', () => {
  for (const bad of [null, undefined, {}, [], { facilities: 'x', notes: null, fixed: 3 }, { facilities: [{ key: 'komoan' }], notes: [{}], fixed: [{}] }]) {
    const v = H.build(bad, D);
    assert.equal(Array.isArray(v.status), true);
    assert.deepEqual(v.markIds, []);
  }
});

test('shouldRefresh: 5 分以上たっていれば取り直す', () => {
  assert.equal(H.shouldRefresh(0, 1000), true);
  assert.equal(H.shouldRefresh(1000, 1000 + 4 * 60 * 1000), false);
  assert.equal(H.shouldRefresh(1000, 1000 + 5 * 60 * 1000), true);
});

test('build: 固定申し送り・看護からの申し送り（A3 の申し送り書と同じ中身）を人ごとに分ける', () => {
  const v = H.build({ facilities: [], notes: [], fixed: [], sheet: [
    { resident_id: 5, field: 'bowel', kind: 'dated', body: '便秘に注意', until_date: null },
    { resident_id: 5, field: 'med', kind: 'dated', body: '頓服は **1 日 1 回まで**', until_date: '2026-12-05' },
    { resident_id: 5, field: 'ointment', kind: 'dated', body: '   ', until_date: null },
    { resident_id: 5, field: 'note', kind: 'dated', body: '入浴は最後', until_date: '2026-12-08' },
    { resident_id: 5, field: 'meal', kind: 'base', body: '一口大', until_date: null },
    { resident_id: 5, field: 'note', kind: 'base', body: 'ずっとの文', until_date: null },
    { resident_id: 6, field: 'period', kind: 'base', body: '痛み止め', until_date: null },
    { resident_id: 6, field: 'xyz', kind: 'base', body: '知らない欄', until_date: null },
  ] }, D);
  const five = v.byResident['5'].sheet;
  assert.deepEqual(five.nurse, [{ label: '投薬', body: '頓服は **1 日 1 回まで**', until: '12/5まで', ended: false }, { label: '排便', body: '便秘に注意', until: '', ended: false }]);
  assert.deepEqual(five.dated, [{ label: '', body: '入浴は最後', until: '12/8まで', ended: false }]);
  assert.deepEqual(five.base.map(x => [x.label, x.body]), [['特記事項', 'ずっとの文'], ['食事', '一口大']]);
  assert.deepEqual(v.byResident['6'].sheet.base.map(x => x.label), ['生理期間']);
  assert.deepEqual(v.sheetIds, ['5']);                 // 看護の指示か期間つきがある人だけ
  assert.equal(v.any, true);
  assert.equal(v.band, false);                         // 申し送り書の中身しか無い日は、上の帯を出さない
  assert.deepEqual(v.markIds, []);                     // タブの印は、事業所からの当日の申し送りだけ（今までどおり）
});

test('build: sheet が無い返り値（古い関数）でも今までどおり', () => {
  const v = H.build(data, D);
  assert.deepEqual(v.byResident['1'].sheet, { nurse: [], dated: [], base: [] });
  assert.deepEqual(v.sheetIds, []);
});

test('emphasis: ** で囲んだ所だけ強調・閉じ忘れは普通の字', () => {
  assert.deepEqual(H.emphasis('頓服は **1 日 1 回まで** です'), [{ text: '頓服は ', strong: false }, { text: '1 日 1 回まで', strong: true }, { text: ' です', strong: false }]);
  assert.deepEqual(H.emphasis('閉じ忘れ **のまま'), [{ text: '閉じ忘れ **のまま', strong: false }]);
  assert.deepEqual(H.emphasis('**全部**'), [{ text: '全部', strong: true }]);
  assert.deepEqual(H.emphasis(''), []);
  assert.deepEqual(H.emphasis(null), []);
});

test('build: 前の日で終わった指示は「で終了」・日報の日付から始まる指示は「から」', () => {
  const v = H.build({ facilities: [], notes: [], fixed: [], sheet: [
    { resident_id: 5, field: 'med', kind: 'dated', body: 'きのうまで', start_date: '2026-11-20', until_date: Y },
    { resident_id: 5, field: 'eye', kind: 'dated', body: 'きょうから', start_date: D, until_date: '2026-12-03' },
    { resident_id: 5, field: 'bowel', kind: 'dated', body: 'きょうまで', start_date: '2026-11-20', until_date: D },
  ] }, D);
  assert.deepEqual(v.byResident['5'].sheet.nurse.map(x => [x.body, x.until, x.ended]),
    [['きのうまで', '11/27で終了', true], ['きょうから', '11/28から・12/3まで', false], ['きょうまで', '11/28まで', false]]);
});

test('build: 上の帯は、事業所の分か期間つき固定がある時に出す', () => {
  assert.equal(H.build(data, D).band, true);
  assert.equal(H.build({ facilities: [], notes: [], fixed: [{ id: 1, resident_id: 2, body: '薬', source: 'gh', start_date: Y, until_date: null, created_by: '' }], sheet: [] }, D).band, true);
  assert.equal(H.build({ facilities: [], notes: [], fixed: [], sheet: [] }, D).band, false);
});

test('build: 短期入所の方への申し送りは、前の日と当日の分を名前つきで返す', () => {
  const v = H.build({ facilities: [], notes: [], fixed: [], sheet: [], guests: [
    { facility: 'komorebi', target_date: Y, name: '架空', body: '本日より短期入所利用' },
    { facility: 'komoan', target_date: D, name: '見本', body: '当日の分' },
    { facility: 'komorebi', target_date: '2026-11-20', name: '古い', body: '前の週' },
    { facility: 'komorebi', target_date: Y, name: '空', body: '  ' },
  ] }, D);
  assert.deepEqual(v.guests.map(g => [g.name, g.facility, g.day, g.body]), [['架空', 'こもれび', '11/27（金）', '本日より短期入所利用'], ['見本', 'こも庵', '11/28（土）', '当日の分']]);
  assert.equal(v.any, true);
  assert.equal(v.band, false);
  assert.deepEqual(H.build(data, D).guests, []);
});
