const test = require('node:test');
const assert = require('node:assert/strict');
const S = require('./sleep_logic.js');

const st = (o) => Object.assign({ sh: null, sm: null, eh: null, em: null, note: '' }, o);

test('HOURS: 18 時から始まる 24 個（18〜23→0〜17）', () => {
  assert.equal(S.HOURS.length, 24);
  assert.deepEqual(S.HOURS.slice(0, 3), [18, 19, 20]);
  assert.deepEqual(S.HOURS.slice(5, 8), [23, 0, 1]);
  assert.equal(S.HOURS[23], 17);
});
test('MINUTES: 10 分刻み', () => assert.deepEqual(S.MINUTES, [0, 10, 20, 30, 40, 50]));
test('timeLabel: 分 → 時:分（先頭の 0 は付けない）', () => {
  assert.equal(S.timeLabel(22 * 60), '22:00'); assert.equal(S.timeLabel(90), '1:30'); assert.equal(S.timeLabel(null), '');
});

test('decide: 何も入っていない新しい行 → 何もしない', () => {
  assert.deepEqual(S.decide(st({}), false), { action: 'none' });
});
test('decide: 何も入っていない保存済みの行 → 消す', () => {
  assert.deepEqual(S.decide(st({}), true), { action: 'delete' });
});
test('decide: 開始だけ → 開始だけ保存', () => {
  assert.deepEqual(S.decide(st({ sh: 22, sm: 0 }), false),
    { action: 'save', fields: { start_min: 1320, end_min: null, wake_note: null } });
});
test('decide: 開始と終了（日をまたぐ）→ 保存', () => {
  assert.deepEqual(S.decide(st({ sh: 22, sm: 0, eh: 1, em: 30, note: ' トイレ ' }), false),
    { action: 'save', fields: { start_min: 1320, end_min: 90, wake_note: 'トイレ' } });
});
test('decide: 終了だけ・理由だけでも保存できる', () => {
  assert.deepEqual(S.decide(st({ eh: 5, em: 0 }), false).fields, { start_min: null, end_min: 300, wake_note: null });
  assert.deepEqual(S.decide(st({ note: 'トイレ' }), false).fields, { start_min: null, end_min: null, wake_note: 'トイレ' });
});
test('decide: 時だけ選んで分がまだ → その時刻は保存しない・案内を出す', () => {
  // 新しい行でほかに何も無い＝まだ送らない
  assert.deepEqual(S.decide(st({ sh: 22 }), false), { action: 'none', hint: S.HINT_MINUTE });
  // 理由は入っている＝理由だけ保存し、案内は出す
  assert.deepEqual(S.decide(st({ sh: 22, note: 'トイレ' }), false),
    { action: 'save', fields: { start_min: null, end_min: null, wake_note: 'トイレ' }, hint: S.HINT_MINUTE });
  // 分だけ選んだ時も同じ
  assert.equal(S.decide(st({ em: 30 }), false).hint, S.HINT_MINUTE);
});
test('decide: 保存済みの行で時刻を選びかけ → 消さない（何もしない）', () => {
  assert.deepEqual(S.decide(st({ sh: 22 }), true), { action: 'none', hint: S.HINT_MINUTE });
});
test('decide: 開始と終了が同じ時刻 → 保存しない', () => {
  assert.deepEqual(S.decide(st({ sh: 22, sm: 0, eh: 22, em: 0 }), false), { action: 'none', error: S.SAME_TIME_ERROR });
});
test('decide: 理由は 100 字で切る・空白だけは空', () => {
  assert.equal(S.decide(st({ note: 'あ'.repeat(120) }), false).fields.wake_note.length, 100);
  assert.deepEqual(S.decide(st({ note: '　 ' }), false), { action: 'none' });
});

test('stateFromRecord: 行 → 画面の選択', () => {
  assert.deepEqual(S.stateFromRecord({ start_min: 1320, end_min: 90, wake_note: 'トイレ' }), { sh: 22, sm: 0, eh: 1, em: 30, note: 'トイレ' });
  assert.deepEqual(S.stateFromRecord(null), { sh: null, sm: null, eh: null, em: null, note: '' });
  assert.deepEqual(S.stateFromRecord({ start_min: 0, end_min: null, wake_note: null }), { sh: 0, sm: 0, eh: null, em: null, note: '' });
});
test('sameFields: 同じ中身か', () => {
  assert.equal(S.sameFields({ start_min: 1320, end_min: null, wake_note: null }, { id: 1, start_min: 1320, end_min: null, wake_note: null }), true);
  assert.equal(S.sameFields({ start_min: 1320, end_min: null, wake_note: 'a' }, { start_min: 1320, end_min: null, wake_note: null }), false);
  assert.equal(S.sameFields({ start_min: 0, end_min: null, wake_note: null }, { start_min: null, end_min: null, wake_note: null }), false);
});

test('sortRows: 18 時起点の時刻順・時刻なしは id 順で末尾', () => {
  const rows = [
    { id: 5, start_min: 110, end_min: 300 },     // 1:50
    { id: 9, start_min: null, end_min: null },   // 時刻なし
    { id: 7, start_min: 1320, end_min: 90 },     // 22:00
    { id: 8, start_min: null, end_min: 60 },     // 終了だけ 1:00
    { id: 6, start_min: null, end_min: null },   // 時刻なし
  ];
  assert.deepEqual(S.sortRows(rows).map(r => r.id), [7, 8, 5, 6, 9]);
  assert.equal(rows[0].id, 5); // 元の並びは変えない
});

test('buildCopyText: 名前なし・時刻順・途中覚醒の文', () => {
  const rows = [
    { id: 2, start_min: 110, end_min: 300, wake_note: null },
    { id: 1, start_min: 1320, end_min: 90, wake_note: 'トイレ' },
  ];
  assert.equal(S.buildCopyText(rows), '睡眠　22:00〜1:30（途中覚醒：トイレ）　1:50〜5:00');
});
test('buildCopyText: 片方だけ・理由だけ・改行は空白に', () => {
  assert.equal(S.buildCopyText([{ id: 1, start_min: 1320, end_min: null, wake_note: null }]), '睡眠　22:00〜');
  assert.equal(S.buildCopyText([{ id: 1, start_min: null, end_min: 300, wake_note: null }]), '睡眠　〜5:00');
  assert.equal(S.buildCopyText([{ id: 1, start_min: null, end_min: null, wake_note: 'トイレ\n物音' }]), '睡眠　（途中覚醒：トイレ　物音）');
});
test('buildCopyText: 行が無い・中身が無い → 空文字', () => {
  assert.equal(S.buildCopyText([]), '');
  assert.equal(S.buildCopyText(null), '');
  assert.equal(S.buildCopyText([{ id: null, start_min: null, end_min: null, wake_note: null }]), '');
});
