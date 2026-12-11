// 睡眠記録（寝ていた時間の行）の判定（純粋関数）。report.html と node の両方から読む UMD。
// 設計: docs/superpowers/specs/2026-12-11-sleep-spans-design.md
// 画面の 1 行 state = { sh, sm, eh, em, note }（時・分は数か null・note は文字）
// 保存する形 fields = { start_min, end_min, wake_note }（時刻は 0 時からの分・無い欄は null）
(function (root, factory) {
  const mod = factory();
  if (typeof module === 'object' && module.exports) module.exports = mod;
  if (typeof root !== 'undefined') root.SleepLogic = mod;
})(typeof window !== 'undefined' ? window : this, function () {
  // 夜勤の方が選びやすいよう、時の並びは 18 時から始める
  const FLOW_FROM_HOUR = 18;
  const HOURS = []; for (let i = 0; i < 24; i++) HOURS.push((FLOW_FROM_HOUR + i) % 24);
  const MINUTES = [0, 10, 20, 30, 40, 50];
  const DAY = 1440, FLOW_FROM = FLOW_FROM_HOUR * 60;
  const NOTE_MAX = 100;
  const HINT_MINUTE = '時と分の両方を選ぶと、その時刻が保存されます';
  const SAME_TIME_ERROR = '「何時から」と「何時まで」が同じ時刻です。選び直してください（保存していません）';

  function isNum(v) { return typeof v === 'number' && Number.isFinite(v); }
  function toMin(h, m) { return isNum(h) && isNum(m) ? h * 60 + m : null; }
  /** 18:00 を 0 とした位置（22:00 → 1:50 の順に並べるため） */
  function flowPos(min) { return isNum(min) ? (min - FLOW_FROM + DAY) % DAY : null; }
  function timeLabel(min) { return isNum(min) ? `${Math.floor(min / 60)}:${String(min % 60).padStart(2, '0')}` : ''; }
  /** 理由・メモ：前後の空白（全角も）を落とし、100 字で切る。空なら null */
  function cleanNote(note) {
    const s = String(note == null ? '' : note).replace(/^[\s　]+|[\s　]+$/g, '').slice(0, NOTE_MAX);
    return s === '' ? null : s;
  }

  /**
   * 画面の 1 行 → 何をするか。hasId: その行がもう保存されているか。
   *  {action:'save', fields, hint?}  保存する（新しい行なら追加・保存済みなら書き換え）
   *  {action:'delete'}               保存済みの行が空になった＝消す
   *  {action:'none', hint?|error?}   何も送らない
   * 時だけ・分だけ選んだ時刻は「まだ無い」として扱い、案内を出す（選びかけを 0 分で勝手に保存しない）。
   */
  function decide(state, hasId) {
    const start = toMin(state.sh, state.sm), end = toMin(state.eh, state.em);
    const pending = (isNum(state.sh) !== isNum(state.sm)) || (isNum(state.eh) !== isNum(state.em));
    const note = cleanNote(state.note);
    if (start !== null && end !== null && start === end) return { action: 'none', error: SAME_TIME_ERROR };
    if (start === null && end === null && note === null) {
      if (pending) return { action: 'none', hint: HINT_MINUTE };
      return hasId ? { action: 'delete' } : { action: 'none' };
    }
    const out = { action: 'save', fields: { start_min: start, end_min: end, wake_note: note } };
    if (pending) out.hint = HINT_MINUTE;
    return out;
  }

  /** 保存済みの行 → 画面の 1 行 */
  function stateFromRecord(rec) {
    if (!rec) return { sh: null, sm: null, eh: null, em: null, note: '' };
    const part = (min) => isNum(min) ? [Math.floor(min / 60), min % 60] : [null, null];
    const s = part(rec.start_min), e = part(rec.end_min);
    return { sh: s[0], sm: s[1], eh: e[0], em: e[1], note: rec.wake_note || '' };
  }

  function sameFields(fields, rec) {
    if (!fields || !rec) return false;
    return ['start_min', 'end_min', 'wake_note'].every(k => (fields[k] == null ? null : fields[k]) === (rec[k] == null ? null : rec[k]));
  }

  /** 18 時起点の時刻順（開始が無ければ終了で比べる）。時刻なしは id 順で末尾。元の並びは変えない */
  function sortRows(rows) {
    const key = (r) => flowPos(isNum(r.start_min) ? r.start_min : r.end_min);
    const idOf = (r) => (r.id == null ? Infinity : r.id);
    return (rows || []).slice().sort((a, b) => {
      const ka = key(a), kb = key(b);
      if (ka === null && kb === null) return idOf(a) - idOf(b);
      if (ka === null) return 1;
      if (kb === null) return -1;
      return ka - kb || idOf(a) - idOf(b);
    });
  }

  /**
   * ほかの書類へ貼る文（名前は入れない・2026-12-11 オーナー指示）。
   * 例: 睡眠　22:00〜1:30（途中覚醒：トイレ）　1:50〜5:00
   * 中身のある行が 1 つも無ければ空文字。
   */
  function buildCopyText(rows) {
    const parts = sortRows(rows).map(r => {
      const hasTime = isNum(r.start_min) || isNum(r.end_min);
      const note = cleanNote(String(r.wake_note == null ? '' : r.wake_note).replace(/[\r\n]+/g, '　'));
      if (!hasTime && note === null) return '';
      return (hasTime ? `${timeLabel(r.start_min)}〜${timeLabel(r.end_min)}` : '') + (note !== null ? `（途中覚醒：${note}）` : '');
    }).filter(Boolean);
    return parts.length ? `睡眠　${parts.join('　')}` : '';
  }

  return { HOURS, MINUTES, NOTE_MAX, HINT_MINUTE, SAME_TIME_ERROR,
    toMin, flowPos, timeLabel, cleanNote, decide, stateFromRecord, sameFields, sortRows, buildCopyText };
});
