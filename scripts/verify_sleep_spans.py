#!/usr/bin/env python3
"""
report.html 睡眠記録（寝ていた時間の行）の画面確認（本番 Supabase・本番 URL 不使用）。
python3 -m http.server でこの作業フォルダを配信し、REST 応答を全てモックする。
設計: docs/superpowers/specs/2026-12-11-sleep-spans-design.md

実行:
  cd "gh-report-sleep" && python3 scripts/verify_sleep_spans.py
"""
import json
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PORT = 8812
BASE = f"http://127.0.0.1:{PORT}"
GH = 6
DATE = "2026-12-11"
RESIDENTS = [
    {"id": 101, "name": "見本一郎", "gh_num": GH, "active": True, "sort_order": 1},
    {"id": 102, "name": "見本二郎", "gh_num": GH, "active": True, "sort_order": 2},
]
TARGETS = [{"resident_id": 102}]   # 欄を出すのは 102 番の人だけ
FAKE_SESSION = {
    "access_token": "fake-token", "token_type": "bearer", "expires_in": 3600,
    "expires_at": int(time.time()) + 3600, "refresh_token": "fake-refresh",
    "user": {"id": "11111111-1111-1111-1111-111111111111", "email": "staff@example.com"},
}
COLS = ("id", "resident_id", "start_min", "end_min", "wake_note")
results = []
SEQ = [0]


def record(name, ok, detail=""):
    results.append((name, ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


def setup(page, *, rows=None, calls=None, gets=None, targets=TARGETS, get_fail=False, target_fail=False, post_delay=0, post_fail=None):
    rows = [] if rows is None else rows
    calls = [] if calls is None else calls
    gets = [] if gets is None else gets

    def handle(route):
        req = route.request
        url, method = req.url, req.method
        if "/rest/v1/sleep_log_residents" in url:
            if target_fail:
                route.fulfill(status=404, content_type="application/json", body=json.dumps({"code": "42P01", "message": "no table"}))
                return
            route.fulfill(status=200, content_type="application/json", body=json.dumps(targets))
            return
        if "/rest/v1/sleep_spans" in url:
            q = {k: vals[0] for k, vals in parse_qs(urlparse(url).query).items()}
            if method == "GET":
                gets.append(url)
                if get_fail:
                    route.fulfill(status=404, content_type="application/json", body=json.dumps({"code": "42P01", "message": "no table"}))
                    return
                want = q.get("report_date", "").replace("eq.", "")
                out = [r for r in rows if r.get("report_date", want) == want]
                if "resident_id" in q:
                    out = [r for r in out if str(r.get("resident_id")) == q["resident_id"].replace("eq.", "")]
                route.fulfill(status=200, content_type="application/json", body=json.dumps([{k: r.get(k) for k in COLS} for r in out]))
                return
            payload = json.loads(req.post_data) if req.post_data else None
            calls.append({"method": method, "url": url, "body": payload})
            if post_delay:
                time.sleep(post_delay / 1000)
            if post_fail and post_fail[0] > 0:
                post_fail[0] -= 1
                route.fulfill(status=500, content_type="application/json", body=json.dumps({"message": "mock failure"}))
                return
            rid = int(q.get("id", "eq.0").replace("eq.", ""))
            target = next((r for r in rows if r.get("id") == rid), None)
            if method == "DELETE":
                if target is None:
                    route.fulfill(status=200, content_type="application/json", body="[]")
                    return
                rows[:] = [r for r in rows if r is not target]
                route.fulfill(status=200, content_type="application/json", body=json.dumps([{"id": rid}]))
                return
            if method == "PATCH":
                if target is None:
                    route.fulfill(status=200, content_type="application/json", body="[]")
                    return
                target.update(payload)
                route.fulfill(status=200, content_type="application/json", body=json.dumps([{k: target.get(k) for k in COLS}]))
                return
            SEQ[0] += 1
            row = dict(payload, id=900 + SEQ[0])
            rows.append(row)
            route.fulfill(status=201, content_type="application/json", body=json.dumps([{k: row.get(k) for k in COLS}]))
            return
        if "/rest/v1/rpc/" in url:
            route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "current": {}}))
            return
        if "/rest/v1/reports" in url and method == "GET":
            route.fulfill(status=200, content_type="application/json", body="null")
            return
        if "/rest/v1/residents" in url:
            route.fulfill(status=200, content_type="application/json", body=json.dumps(RESIDENTS))
            return
        route.fulfill(status=200, content_type="application/json", body="[]")

    page.add_init_script(
        "window.localStorage.setItem('sb-vqeoutrlvdydxenaspas-auth-token', " + json.dumps(json.dumps(FAKE_SESSION)) + ");")
    page.route("**/auth/v1/**", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(FAKE_SESSION)))
    page.route("**/rest/v1/**", handle)
    return rows, calls, gets


def open_page(browser, gh=GH, width=390, date=DATE, **kw):
    page = browser.new_page(viewport={"width": width, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    dialogs = kw.pop("dialogs", None)
    accept = kw.pop("accept_dialog", True)

    def on_dialog(d):
        if dialogs is not None:
            dialogs.append(d.message)
        d.accept() if accept else d.dismiss()
    page.on("dialog", on_dialog)
    rows, calls, gets = setup(page, **kw)
    page.goto(f"{BASE}/report.html?gh={gh}&date={date}", wait_until="domcontentloaded")
    page.wait_for_function(f"() => reportLoadedFor === '{date}'", timeout=8000)
    # 既定は 1 人ずつ表示。台本は全員の欄を同時に見るので、中の部品を直接呼んで全員を出す
    page.evaluate("() => { if (typeof toggleResidentTabsAll === 'function' && document.getElementById('resident-tabs-bar').children.length) toggleResidentTabsAll(); }")
    return page, rows, calls, gets, errors


def srow(page, i=0):
    return page.locator(".sleep-row:visible").nth(i)


def settle(page, calls, n, timeout=3000):
    end = time.time() + timeout / 1000
    while time.time() < end and len(calls) < n:
        page.wait_for_timeout(50)
    page.wait_for_timeout(150)


def main():
    busy = subprocess.run(["lsof", "-nP", f"-iTCP:{PORT}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout.strip()
    if busy:
        print(f"配信の残りがあります（{PORT} 番）。止めてからやり直してください:\n{busy}")
        sys.exit(2)
    server = subprocess.Popen([sys.executable, "-m", "http.server", str(PORT)], cwd=str(ROOT),
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.7)
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()

            # 1. 出す相手・最初の見え方
            page, rows, calls, gets, errors = open_page(b)
            record("欄は印の付いた 1 人だけに出る", page.locator(".sleep-block").count() == 1
                   and page.locator(".resident-entry[data-resident-id='102'] .sleep-block").count() == 1)
            record("最初から空の 1 行が見えている", page.locator(".sleep-row:visible").count() == 1 and srow(page).locator(".sleep-sh").is_enabled())
            record("読み込みは 1 回だけ", len(gets) == 1, str(len(gets)))
            hours = srow(page).locator(".sleep-sh option").all_inner_texts()
            record("時の並びは 18時 から", hours[:3] == ["時", "18時", "19時"] and len(hours) == 25, str(hours[:3]))
            record("見出しに「12/10夕〜12/11朝」", page.locator(".sleep-date").inner_text() == "12/10夕〜12/11朝", page.locator(".sleep-date").inner_text())
            record("何も無い間はコピーのボタンを出さない", not page.locator(".sleep-copy-btn").is_visible())

            # 2. 時→分で 1 行だけ入る
            srow(page).locator(".sleep-sh").select_option("22")
            page.wait_for_timeout(300)
            record("時だけ（分まだ）では送らない・案内を出す", calls == [] and "時と分の両方" in srow(page).locator(".sleep-msg").inner_text())
            srow(page).locator(".sleep-sm").select_option("0")
            settle(page, calls, 1)
            body = calls[-1]["body"] if calls else {}
            record("開始がそろったら開始だけ保存", len(calls) == 1 and calls[0]["method"] == "POST" and body.get("start_min") == 1320 and body.get("end_min") is None
                   and body.get("wake_note") is None and body.get("resident_id") == 102 and body.get("report_date") == DATE and body.get("gh_num") == GH,
                   json.dumps(body, ensure_ascii=False))
            record("「保存しました」が出て、案内は消える", srow(page).locator(".sleep-saved").is_visible() and not srow(page).locator(".sleep-msg").is_visible())
            srow(page).locator(".sleep-eh").select_option("1")
            srow(page).locator(".sleep-em").select_option("30")
            settle(page, calls, 2)
            record("終了は同じ行の書き換え（行は増えない）", len(calls) == 2 and calls[1]["method"] == "PATCH" and "id=eq." in calls[1]["url"]
                   and calls[1]["body"].get("end_min") == 90 and len(rows) == 1, f"{[c['method'] for c in calls]} rows={len(rows)}")
            srow(page).locator(".sleep-note").fill("トイレ")
            srow(page).locator(".sleep-note").blur()
            settle(page, calls, 3)
            record("理由を入れて欄を離れると保存", len(calls) == 3 and calls[2]["body"].get("wake_note") == "トイレ" and rows[0].get("wake_note") == "トイレ")

            # 3. 行を追加
            page.locator(".sleep-add-btn").click()
            record("「＋ 行を追加」で空の行が増える（まだ送らない）", page.locator(".sleep-row:visible").count() == 2 and len(calls) == 3)
            r2 = srow(page, 1)
            r2.locator(".sleep-sh").select_option("1"); r2.locator(".sleep-sm").select_option("50")
            r2.locator(".sleep-eh").select_option("5"); r2.locator(".sleep-em").select_option("0")
            page.wait_for_timeout(900)
            record("2 行目 1:50〜5:00 が別の行として入る", len(rows) == 2 and rows[1].get("start_min") == 110 and rows[1].get("end_min") == 300, json.dumps(rows[1:], ensure_ascii=False))

            # 4. コピー
            page.evaluate("() => { window.__copied = null; navigator.clipboard.writeText = async (t) => { window.__copied = t; }; }")
            record("コピーのボタンが出る", page.locator(".sleep-copy-btn").is_visible())
            copy_h = page.locator(".sleep-copy-btn").bounding_box()["height"]
            record("コピーのボタンの高さは 44px 以上", copy_h >= 44, str(copy_h))
            page.locator(".sleep-copy-btn").click()
            page.wait_for_timeout(200)
            copied = page.evaluate("() => window.__copied")
            record("コピー文＝名前なし・時間と途中覚醒の文", copied == "睡眠　22:00〜1:30（途中覚醒：トイレ）　1:50〜5:00", str(copied))

            # 5. 同じ時刻
            n = len(calls)
            r2.locator(".sleep-eh").select_option("1"); r2.locator(".sleep-em").select_option("50")
            page.wait_for_timeout(500)
            sent_same = [c for c in calls[n:] if c["body"] and c["body"].get("end_min") == 110]
            record("開始と終了が同じ→赤字・その値は送らない", sent_same == [] and "同じ時刻" in r2.locator(".sleep-msg").inner_text(), str(len(calls) - n))
            r2.locator(".sleep-eh").select_option("5"); r2.locator(".sleep-em").select_option("0")
            page.wait_for_timeout(600)
            record("直すと赤字が消える・保存先は 1:50〜5:00", not r2.locator(".sleep-msg").is_visible() and rows[1].get("end_min") == 300)

            # 6. 消す
            dialogs = []
            page.on("dialog", lambda d: dialogs.append(d.message))
            n = len(calls)
            r2.locator(".sleep-del-btn").click()
            settle(page, calls, n + 1)
            record("「消す」→確かめてから消える・画面の行も 1 つに", calls[-1]["method"] == "DELETE" and len(rows) == 1 and page.locator(".sleep-row:visible").count() == 1
                   and any("消しますか" in m for m in dialogs), f"{calls[-1]['method']} rows={len(rows)}")
            n = len(calls)
            srow(page).locator(".sleep-del-btn").click()
            settle(page, calls, n + 1)
            record("最後の 1 行を消す→空の行が出し直される・コピーのボタンは消える", len(rows) == 0 and page.locator(".sleep-row:visible").count() == 1
                   and srow(page).locator(".sleep-sh").input_value() == "" and not page.locator(".sleep-copy-btn").is_visible())
            record("横にはみ出さない（幅 390）", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
            small = page.evaluate("""() => Array.from(document.querySelectorAll('.sleep-block select, .sleep-block input, .sleep-block .sleep-del-btn, .sleep-block .sleep-add-btn'))
                .filter(el => el.offsetParent !== null && el.getBoundingClientRect().height < 44).map(el => el.className)""")
            record("押す所の高さは 44px 以上", small == [], str(small))
            record("画面のエラー 0", errors == [], str(errors))
            page.close()

            # 7. 保存済みの表示（時刻順）・開いただけでは送らない
            saved = [
                {"id": 2, "resident_id": 102, "report_date": DATE, "start_min": 110, "end_min": 300, "wake_note": None},
                {"id": 1, "resident_id": 102, "report_date": DATE, "start_min": 1320, "end_min": 90, "wake_note": "トイレ"},
                {"id": 3, "resident_id": 102, "report_date": "2026-12-10", "start_min": 1260, "end_min": None, "wake_note": None},
            ]
            page, rows, calls, gets, errors = open_page(b, rows=saved)
            r1 = srow(page)
            record("保存済み：時刻順に 2 行（22:00〜1:30 トイレ が先）", page.locator(".sleep-row:visible").count() == 2 and r1.locator(".sleep-sh").input_value() == "22"
                   and r1.locator(".sleep-em").input_value() == "30" and r1.locator(".sleep-note").input_value() == "トイレ"
                   and srow(page, 1).locator(".sleep-sh").input_value() == "1")
            r1.locator(".sleep-sm").select_option("0")
            page.wait_for_timeout(300)
            record("開いただけ・同じ値の選び直しでは送らない", calls == [], str(calls))
            # 8. 日付を切り替える
            page.evaluate("() => { const el = document.getElementById('report-date'); el.value = '2026-12-10'; el.dispatchEvent(new Event('change', { bubbles: true })); }")
            page.wait_for_function("() => reportLoadedFor === '2026-12-10'", timeout=8000)
            page.wait_for_timeout(300)
            record("日付を切り替える→その日の行（21:00〜）と見出しに変わる", page.locator(".sleep-row:visible").count() == 1 and srow(page).locator(".sleep-sh").input_value() == "21"
                   and page.locator(".sleep-date").inner_text() == "12/9夕〜12/10朝", page.locator(".sleep-date").inner_text())
            record("画面のエラー 0（保存済み・日付切替）", errors == [], str(errors))
            page.close()

            # 9. ほかの端末で消された行を書き換えた時
            gone = [{"id": 1, "resident_id": 102, "report_date": DATE, "start_min": 1320, "end_min": None, "wake_note": None}]
            page, rows, calls, gets, errors = open_page(b, rows=gone)
            rows.clear()   # 開いた後に、ほかの端末が消した
            srow(page).locator(".sleep-eh").select_option("5"); srow(page).locator(".sleep-em").select_option("0")
            page.wait_for_timeout(900)
            record("ほかの端末で消されていた→読み直して知らせる（行を勝手に作り直さない）", "ほかの端末" in page.locator(".sleep-block-msg").inner_text()
                   and len(rows) == 0 and srow(page).locator(".sleep-sh").input_value() == "" and errors == [], f"rows={len(rows)} {errors}")
            page.close()

            # 9b. ぶつかった時、同じ人の別の行に打ちかけの文字は残す
            two = [{"id": 1, "resident_id": 102, "report_date": DATE, "start_min": 1320, "end_min": None, "wake_note": None},
                   {"id": 2, "resident_id": 102, "report_date": DATE, "start_min": 110, "end_min": 300, "wake_note": None}]
            page, rows, calls, gets, errors = open_page(b, rows=two)
            del rows[0]    # 開いた後に、ほかの端末が 1 行目だけ消した
            srow(page, 1).locator(".sleep-note").type("物音")   # 2 行目に打ちかけ（欄を離れていない）
            page.evaluate("""() => { const s = document.querySelectorAll('.sleep-row')[0].querySelector('.sleep-eh'); s.value = '1';
                s.dispatchEvent(new Event('change', { bubbles: true })); const m = document.querySelectorAll('.sleep-row')[0].querySelector('.sleep-em');
                m.value = '30'; m.dispatchEvent(new Event('change', { bubbles: true })); }""")
            page.wait_for_timeout(700)
            kept = page.locator(".sleep-row:visible .sleep-note").evaluate_all("els => els.map(e => e.value)")
            record("ぶつかっても、別の行に打ちかけの文字（物音）は消えない", "物音" in kept and "ほかの端末" in page.locator(".sleep-block-msg").inner_text()
                   and page.locator(".sleep-row:visible").count() == 1, f"{kept} rows={page.locator('.sleep-row:visible').count()}")
            page.wait_for_timeout(1800)
            record("打ちかけの文字は、その後ふつうに保存される", len(rows) == 1 and rows[0].get("wake_note") == "物音" and errors == [], f"{rows} {errors}")
            page.close()

            # 10. 遅い回線で続けて選ぶ→行は 1 つ
            page, rows, calls, gets, errors = open_page(b, post_delay=400)
            r1 = srow(page)
            r1.locator(".sleep-sh").select_option("22"); r1.locator(".sleep-sm").select_option("10")
            r1.locator(".sleep-eh").select_option("2"); r1.locator(".sleep-em").select_option("40")
            page.wait_for_timeout(2200)
            posts = [c for c in calls if c["method"] == "POST"]
            record("遅い回線で続けて選ぶ→行は 1 つ・最後の状態（22:10〜2:40）が残る", len(rows) == 1 and len(posts) == 1 and rows[0].get("start_min") == 1330 and rows[0].get("end_min") == 160,
                   f"{json.dumps(rows, ensure_ascii=False)} posts={len(posts)}")
            page.close()

            # 11. 保存の失敗→自動で送り直す
            fail = [1]
            page, rows, calls, gets, errors = open_page(b, post_fail=fail)
            r1 = srow(page)
            r1.locator(".sleep-sh").select_option("23"); r1.locator(".sleep-sm").select_option("0")
            settle(page, calls, 1)
            record("失敗→赤字「保存できていません」・選んだ値は画面に残る", "保存できていません" in r1.locator(".sleep-msg").inner_text() and r1.locator(".sleep-sh").input_value() == "23")
            page.wait_for_timeout(3600)
            record("3 秒後に自動で送り直して入る・赤字が消える", len(rows) == 1 and rows[0].get("start_min") == 1380 and not r1.locator(".sleep-msg").is_visible(), f"rows={len(rows)}")
            page.close()

            # 11b. 追加に失敗した（まだ保存されていない）行を消す→隠れたまま残らない
            fail = [5]
            page, rows, calls, gets, errors = open_page(b, post_fail=fail)
            r1 = srow(page)
            r1.locator(".sleep-sh").select_option("23"); r1.locator(".sleep-sm").select_option("0")
            settle(page, calls, 1)
            r1.locator(".sleep-del-btn").click()
            page.wait_for_timeout(500)
            record("失敗中の未保存の行を消す→行が外れて、空の 1 行が出し直される", page.locator(".sleep-row").count() == 1 and page.locator(".sleep-row:visible").count() == 1
                   and srow(page).locator(".sleep-sh").input_value() == "" and not srow(page).locator(".sleep-msg").is_visible() and len(rows) == 0,
                   f"all={page.locator('.sleep-row').count()} visible={page.locator('.sleep-row:visible').count()}")
            page.close()

            # 11c. 保存済みの行を消そうとして失敗→中身ごと戻る
            keep = [{"id": 1, "resident_id": 102, "report_date": DATE, "start_min": 1320, "end_min": 90, "wake_note": "トイレ"}]
            fail = [5]
            page, rows, calls, gets, errors = open_page(b, rows=keep, post_fail=fail)
            srow(page).locator(".sleep-del-btn").click()
            settle(page, calls, 1)
            r1 = srow(page)
            record("消せなかった行は、中身ごと見える所に戻る（赤字つき）", page.locator(".sleep-row:visible").count() == 1 and r1.locator(".sleep-sh").input_value() == "22"
                   and r1.locator(".sleep-note").input_value() == "トイレ" and "保存できていません" in r1.locator(".sleep-msg").inner_text() and len(rows) == 1)
            page.close()

            # 11d. 理由を打ったまま欄を離れなくても保存される
            page, rows, calls, gets, errors = open_page(b)
            srow(page).locator(".sleep-note").click()
            page.keyboard.type("トイレ")
            page.wait_for_timeout(2300)
            record("理由を打って手を止める→欄を離れなくても保存される", len(rows) == 1 and rows[0].get("wake_note") == "トイレ"
                   and page.evaluate("() => document.activeElement.classList.contains('sleep-note')") and srow(page).locator(".sleep-note").input_value() == "トイレ", f"rows={len(rows)}")
            page.keyboard.type("（2回）")
            page.evaluate("() => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => true }); document.dispatchEvent(new Event('visibilitychange')); }")
            page.wait_for_timeout(500)
            record("打った直後に画面を隠す→待たずに送る・行は増えない", len(rows) == 1 and rows[0].get("wake_note") == "トイレ（2回）", json.dumps(rows, ensure_ascii=False))
            record("画面のエラー 0（理由の保存）", errors == [], str(errors))
            page.close()

            # 11e. 画面に戻った時、触っていなければ読み直す（ほかの端末が足した行が見える）
            page, rows, calls, gets, errors = open_page(b)
            rows.append({"id": 50, "resident_id": 102, "report_date": DATE, "start_min": 1260, "end_min": None, "wake_note": None})
            page.evaluate("() => { document.activeElement && document.activeElement.blur(); document.dispatchEvent(new Event('visibilitychange')); }")
            page.wait_for_timeout(600)
            record("画面に戻る→ほかの端末が足した行（21:00〜）が出る", srow(page).locator(".sleep-sh").input_value() == "21" and len(gets) == 2, f"gets={len(gets)}")
            # 書きかけ（時だけ選んだ）がある間は読み直さない
            page.locator(".sleep-add-btn").click()
            srow(page, 1).locator(".sleep-sh").select_option("2")
            page.evaluate("() => { document.activeElement && document.activeElement.blur(); document.dispatchEvent(new Event('visibilitychange')); }")
            page.wait_for_timeout(500)
            record("書きかけの行がある間は読み直さない（選びかけを消さない）", len(gets) == 2 and srow(page, 1).locator(".sleep-sh").input_value() == "2", f"gets={len(gets)}")
            page.close()

            # 12. 対象の人が居ないホーム・印の表が読めない・行の表が読めない
            page, rows, calls, gets, errors = open_page(b, targets=[])
            record("印が無い：欄なし・行の読み込みにも行かない", page.locator(".sleep-block").count() == 0 and gets == [] and errors == [], f"{len(gets)} {errors}")
            page.close()
            page, rows, calls, gets, errors = open_page(b, target_fail=True)
            record("印の表が読めない：欄が出ないだけ・日報は止まらない", page.locator(".sleep-block").count() == 0 and page.locator(".resident-entry textarea").first.is_enabled() and errors == [], str(errors))
            page.close()
            page, rows, calls, gets, errors = open_page(b, get_fail=True)
            record("行の表が読めない：注意文を出して選べなくする・日報は止めない", page.locator(".sleep-unavailable").is_visible() and srow(page).locator(".sleep-sh").is_disabled()
                   and page.locator(".sleep-add-btn").is_disabled() and page.locator(".resident-entry textarea").first.is_enabled() and errors == [], str(errors))
            page.close()

            # 13. 幅ごとの見た目（スマホ小・iPad 縦・iPad 横）
            for width in (320, 768, 1024):
                page, rows, calls, gets, errors = open_page(b, width=width, rows=[dict(r) for r in saved])
                ok = page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                record(f"横にはみ出さない（幅 {width}）", ok and errors == [], str(errors))
                page.locator(".sleep-block").scroll_into_view_if_needed()
                page.screenshot(path=f"/tmp/sleep_report_{width}.png", full_page=True)
                page.close()
            b.close()
    finally:
        server.terminate()
    failed = [n for n, ok in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} 通過")
    if failed:
        print("落ちた項目:")
        for n in failed:
            print("  -", n)
        sys.exit(1)


if __name__ == "__main__":
    main()
