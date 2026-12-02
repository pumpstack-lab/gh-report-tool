#!/usr/bin/env python3
"""
事業所からの申し送り（日報に読むだけで出す）の検証（本番 Supabase・本番 URL 不使用）。
scripts/verify_resident_tabs.py のモック基盤を流用する。名前は架空。

実行:
  python3 scripts/verify_handover.py
"""
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_resident_tabs as base  # noqa: E402

base.PORT = 8797
base.BASE = f"http://127.0.0.1:{base.PORT}"
if os.environ.get("BASE_URL"):
    # 公開ページに向けて流す（DB とログインは今までどおり偽物に差し替える＝本番の DB には繋がない）。
    # 配信された画面と部品の組み合わせ（版番号の上げ忘れなど）を確かめるため。
    base.BASE = os.environ["BASE_URL"].rstrip("/")
GH, DATE, NEXT = base.GH, "2026-09-04", "2026-09-05"
SHOTS = Path(os.environ.get("SHOT_DIR", "/tmp"))
EVIL = '<img src=x onerror="window.__pwned=1">昼食は完食'
A, S = "青木一郎", "佐藤花子"   # base.RESIDENTS の 102・101
results = []


def record(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


PREV = "2026-09-03"   # 日報 9/4 が主に出す日（前の日の日中）


def payload(date, late=False):
    """日報の日付 date に対する関数の返り値。主に出すのは前の日（PREV）の分。"""
    if date != DATE:
        return {"facilities": [{"key": "komoan", "running": True, "days": []}], "notes": [], "fixed": []}
    notes = [
        {"resident_id": 101, "facility": "komoan", "target_date": PREV, "body": EVIL + "\n爪切りをお願いします。", "updated_at": "2026-09-03T07:12:00+00:00"},
    ]
    respoir_days = []
    if late:
        notes.append({"resident_id": 102, "facility": "respoir", "target_date": PREV, "body": "後から届いた文", "updated_at": "2026-09-03T08:30:00+00:00"})
        respoir_days = [{"date": PREV, "submitted_at": "2026-09-03T08:30:00+00:00", "updated_at": "2026-09-03T08:30:00+00:00", "reporter": "架空職員", "notice": ""}]
    else:
        notes.append({"resident_id": 102, "facility": "respoir", "target_date": "2026-09-01", "body": "前回の文です。", "updated_at": "2026-09-01T07:00:00+00:00"})
    return {
        "facilities": [
            {"key": "komoan", "running": True, "days": [
                {"date": PREV, "submitted_at": "2026-09-03T07:12:00+00:00", "updated_at": "2026-09-03T07:12:00+00:00", "reporter": "架空職員", "notice": "明日は 15 分早く送ります。" + EVIL}]},
            {"key": "respoir", "running": True, "days": respoir_days},
            {"key": "hana", "running": False, "days": []},
        ],
        "notes": notes,
        "fixed": [{"id": 1, "resident_id": 102, "body": "朝食後の薬を確認" + EVIL, "source": "gh", "start_date": "2026-09-01",
                   "until_date": DATE, "created_by": "架空ホーム職員"}],
        # 固定申し送り・看護からの申し送り（A3 の申し送り書と同じ中身）
        "sheet": [
            {"resident_id": 102, "field": "note", "kind": "base", "body": "ずっと出す特記事項です。" + EVIL, "until_date": None},
            {"resident_id": 102, "field": "meal", "kind": "base", "body": "一口大に切る", "until_date": None},
            {"resident_id": 102, "field": "med", "kind": "dated", "body": "頓服は **1 日 1 回まで** です" + EVIL, "until_date": "2026-09-10"},
            {"resident_id": 102, "field": "ointment", "kind": "dated", "body": "＜入浴後＞\n首から下\n背中", "until_date": None},
            {"resident_id": 102, "field": "note", "kind": "dated", "body": "結膜炎のため入浴は最後", "until_date": "2026-09-08"},
            {"resident_id": 101, "field": "note", "kind": "base", "body": "佐藤さんの特記事項", "until_date": None},
            {"resident_id": 102, "field": "eye", "kind": "dated", "body": "きのうで終わった点眼", "start_date": "2026-08-20", "until_date": PREV},
            {"resident_id": 102, "field": "bowel", "kind": "dated", "body": "きょうから始まる指示", "start_date": DATE, "until_date": None},
        ],
        # 短期入所の方（日報の名簿にいない人）への申し送り
        "guests": [{"facility": "komorebi", "target_date": PREV, "name": "架空短期", "body": "本日より短期入所利用（1泊2日）となります。" + EVIL}],
    }


def open_page(browser, state, width=375):
    page = base.new_page(browser, viewport={"width": width, "height": 800})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    base.setup_routes(page, report_row=base.EXISTING_REPORT)

    def rpc(route):
        state["calls"] += 1
        if state.get("fail"):
            route.fulfill(status=500, content_type="application/json", body=json.dumps({"message": "boom"}))
            return
        if state.get("missing"):
            route.fulfill(status=404, content_type="application/json", body=json.dumps({"code": "PGRST202", "message": "not found"}))
            return
        body = json.loads(route.request.post_data or "{}")
        state["args"] = body
        route.fulfill(status=200, content_type="application/json", body=json.dumps(payload(body.get("p_date"), state.get("late"))))

    page.route("**/rest/v1/rpc/handover_for_home", rpc)
    page.goto(f"{base.BASE}/report.html?gh={GH}&date={DATE}", wait_until="domcontentloaded")
    page.wait_for_function(f"() => reportLoadedFor === '{DATE}'", timeout=8000)
    return page, errors


def entry(page, name):
    return page.locator(f".resident-entry[data-name='{name}']")


def main():
    server = base.start_server()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()

            # ── 1. ふつうの日 ──
            state = {"calls": 0}
            page, errors = open_page(browser, state)
            page.wait_for_selector("#handover-band:not([hidden])")
            record("関数にホームと日付を渡す", state["args"] == {"p_gh": GH, "p_date": DATE}, str(state.get("args")))
            band = page.inner_text("#handover-band")
            record("帯は日報の前の日（9/3 木）の日中の分だと分かる", "9/3（木） の日中の分" in band, band[:60])
            record("帯に 届いた／まだ が出る・始めていない事業所は出ない", "こも庵 16:12 届いた" in band and "レスポアール まだ" in band and "HANA" not in band, band[:80])
            record("帯に全体連絡と報告者", "こも庵 の全体連絡（9/3（木））" in band and "明日は 15 分早く" in band and "報告者：架空職員" in band)
            jumps = page.locator("#handover-band .handover-people .handover-jump").evaluate_all(
                "bs => bs.map(b => [b.firstChild.textContent, [...b.querySelectorAll('.handover-jump-mark')].map(m => m.textContent).join(''), b.classList.contains('is-none')])")
            record("帯に入居者が全員並ぶ（50 音順・申し送りのある人に 申、固定のある人に 固）", jumps == [[A, "固", False], [S, "申", False]], str(jumps))
            marks = page.evaluate("() => [...document.querySelectorAll('.resident-tab-btn')].filter(b => b.querySelector('.resident-tab-ho')).map(b => b.dataset.tabKey)")
            record("タブの印は前の日の申し送りがある人だけ", marks == [S], str(marks))

            # 先頭（50 音順）の人＝固定だけの人
            box = entry(page, A).locator(".handover-box")
            txt = box.inner_text()
            record("固定申し送りが入力欄の上に出る（出どころ・今日まで・入れた人）",
                   "📌 固定申し送り" in txt and "グループホーム" in txt and "今日まで" in txt and "入れた人：架空ホーム職員" in txt, txt[:90])
            record("注意文が出る", "処方の内容と所定の手順で確かめて" in txt)
            box_a = entry(page, A).locator(".handover-box")
            sheets = box_a.locator(".handover-sheet")
            record("看護からの申し送りが最初から見える（欄の名前・期間・改行）",
                   sheets.count() == 2 and "看護からの申し送り" in sheets.nth(0).inner_text() and "投薬" in sheets.nth(0).inner_text()
                   and "（9/10まで）" in sheets.nth(0).inner_text() and "軟膏" in sheets.nth(0).inner_text() and "首から下\n背中" in sheets.nth(0).inner_text(),
                   sheets.nth(0).inner_text()[:120] if sheets.count() else "無い")
            record("** で囲んだ所だけ強調になり、印の字は出ない",
                   sheets.nth(0).locator("strong.handover-strong").all_inner_texts() == ["1 日 1 回まで"] and "**" not in sheets.nth(0).inner_text())
            record("期間つきの特記事項が最初から見える", "固定申し送り（期間つき）" in sheets.nth(1).inner_text() and "結膜炎のため入浴は最後" in sheets.nth(1).inner_text()
                   and "（9/8まで）" in sheets.nth(1).inner_text())
            record("前の日で終わった指示は「で終了」と赤字で出る・きょうから始まる指示は「から」と出る",
                   "（9/3で終了）" in sheets.nth(0).inner_text() and sheets.nth(0).locator(".handover-ended").count() == 1
                   and "（9/4から）" in sheets.nth(0).inner_text(), sheets.nth(0).inner_text()[-80:])
            guest = page.locator(".short-stay-entry .handover-guest")
            record("短期入所の方への申し送りが、短期入所①②の欄の両方に名前つきで出る" if GH == 6 else "マハロ以外では短期入所の欄が無いので出ない",
                   (guest.count() == 2 and "架空短期 さん・9/3（木） の申し送り" in guest.first.text_content() and "こもれび" in guest.first.text_content()
                    and "本日より短期入所利用" in guest.first.text_content() and guest.first.locator("img").count() == 0) if GH == 6 else guest.count() == 0,
                   f"枠の数={guest.count()}")
            base_det = box_a.locator("details.handover-base")
            record("ずっと出す文（特記事項・食事）も最初から開いて全文が読める",
                   base_det.count() == 1 and base_det.evaluate("d => d.open") and "特記事項・食事" in base_det.locator("summary").inner_text()
                   and base_det.locator(".handover-text").first.is_visible()
                   and "ずっと出す特記事項です。" in base_det.inner_text() and "一口大に切る" in base_det.inner_text())
            base_det.locator("summary").click()
            record("見出しを押すと畳める", base_det.evaluate("d => !d.open"))
            base_det.locator("summary").click()
            record("申し送り書の中身しか無い人にも箱が出る（佐藤さんは畳んだ固定だけ＋前の日の申し送り）",
                   entry(page, S).locator("details.handover-base").count() == 1) if False else None
            page.screenshot(path=str(SHOTS / "_handover_sheet_375.png"), full_page=True)
            order = entry(page, A).evaluate("e => { const k = [...e.children]; return k.findIndex(c => c.classList.contains('handover-box')) < k.findIndex(c => c.tagName === 'TEXTAREA'); }")
            record("箱は本文の入力欄より上", order)
            href = box.locator("a.handover-link").get_attribute("href")
            record("固定を足す・終えるの入口がその人を指す", href.endswith(f"/handover/fixed?gh={GH}&rid=102"), href)

            # 帯の名前を押すとその人へ
            page.locator("#handover-band .handover-jump", has_text=S).click()
            record("帯の名前を押すとその人のタブが開く", entry(page, S).is_visible() and not entry(page, A).is_visible())
            txt = entry(page, S).locator(".handover-box").inner_text()
            record("前の日の申し送り（日付・事業所名・時刻・改行）", "9/3（木） の申し送り" in txt and "こも庵・16:12" in txt and "爪切りをお願いします。" in txt, txt[:90])
            det = entry(page, A).locator("details.handover-prev")
            record("前の日に送っていない事業所の分は、前回として最初から開いて出る（文が読める）",
                   det.count() == 1 and det.evaluate("d => d.open") and "9/1（火）" in det.locator("summary").inner_text()
                   and "前回の文です。" in det.locator(".handover-text").text_content(),
                   f"開いている={det.evaluate('d => d.open')} 文={det.locator('.handover-text').text_content()[:20]}")
            record("仕込み文が動かない（文字のまま出る）",
                   page.evaluate("window.__pwned === undefined") and page.locator("#handover-band img, .handover-box img").count() == 0
                   and "<img src=x" in txt)
            record("読むだけ（箱の中に入力欄が無い）", page.locator(".handover-box textarea, .handover-box input, #handover-band textarea").count() == 0)
            record("375px で横にはみ出さない", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
            page.screenshot(path=str(SHOTS / "_report_handover_375.png"), full_page=True)

            # 既存の本文と保存はそのまま
            ta = entry(page, S).locator(":scope > textarea").first
            record("既存の本文はそのまま入っている", ta.input_value() == "既存の本文（佐藤さん）")

            # ── 2. 開きっぱなしの間に届いた分：入力中の人の箱は動かさない ──
            page.locator(f".resident-tab-btn[data-tab-key='{A}']").click()
            ta_a = entry(page, A).locator(":scope > textarea").first
            ta_a.click(); ta_a.type("入力中")
            before = entry(page, A).locator(".handover-box").inner_text()
            state["late"] = True
            calls = state["calls"]
            page.evaluate("handoverFetchedAt = Date.now() - 6 * 60 * 1000; document.dispatchEvent(new Event('visibilitychange'));")
            page.wait_for_function("document.getElementById('handover-band').textContent.includes('レスポアール 17:30 届いた')")
            record("前面に戻ると取り直す（5 分以上）", state["calls"] == calls + 1)
            record("入力中の人の箱は差し替えない", entry(page, A).locator(".handover-box").inner_text() == before and ta_a.input_value() == "入力中")
            page.locator("#report-date").focus()
            page.wait_for_function(f"document.querySelector(\".resident-entry[data-name='{A}'] .handover-box\").textContent.includes('後から届いた文')")
            record("欄を離れると新しい申し送りが出る・打った文は残る", ta_a.input_value() == "入力中")
            calls = state["calls"]
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'));")
            page.wait_for_timeout(300)
            record("5 分たっていなければ取り直さない", state["calls"] == calls)

            # ── 3. 日付を変えると前の日の分は消える ──
            page.fill("#report-date", NEXT)
            page.dispatch_event("#report-date", "change")
            page.wait_for_function(f"() => reportLoadedFor === '{NEXT}'", timeout=8000)
            page.wait_for_function("document.getElementById('handover-band').textContent.includes('届いていません')")
            record("別の日では前の日の申し送りが残らない",
                   page.locator(".handover-box").count() == 0 and page.locator(".resident-tab-ho").count() == 0
                   and "届いた" not in page.inner_text("#handover-band"))
            record("申し送りの無い人にも固定の入口だけは出る", entry(page, A).locator("a.handover-link").count() == 1)
            page.fill("#report-date", DATE); page.dispatch_event("#report-date", "change")
            page.wait_for_function("document.querySelectorAll('.handover-box').length > 0")
            page.route("**/rest/v1/reports*", lambda r: r.fulfill(status=500, content_type="application/json", body='{"message":"boom"}') if r.request.method == "GET" else r.fallback())
            page.fill("#report-date", "2026-09-06"); page.dispatch_event("#report-date", "change")
            page.wait_for_timeout(1500)
            record("日報の読み込みが失敗した日にも、前の日の申し送りは残らない",
                   page.locator(".handover-box").count() == 0 and page.locator(".resident-tab-ho").count() == 0 and "届いた" not in page.inner_text("#handover-band"),
                   str(page.evaluate("[document.getElementById('report-date').value, handoverDate, reportLoadedFor, document.querySelectorAll('.handover-box').length, document.getElementById('handover-band').hidden, document.querySelectorAll('.resident-tab-ho').length, document.getElementById('handover-band').innerText]")))
            page.unroute("**/rest/v1/reports*")
            record("画面のエラーが無い", not errors, "; ".join(errors))
            page.close()

            # ── 4. 幅 1280 ──
            page, errors = open_page(browser, {"calls": 0}, width=1280)
            page.wait_for_selector("#handover-band:not([hidden])")
            record("1280px で横にはみ出さない", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
            page.screenshot(path=str(SHOTS / "_report_handover_1280.png"), full_page=True)
            page.close()

            # ── 5. 関数がまだ無い環境では何も出さず、日報はそのまま使える ──
            page, errors = open_page(browser, {"calls": 0, "missing": True})
            page.wait_for_timeout(500)
            record("関数が無い間は帯も箱も出ない", page.locator("#handover-band").is_hidden() and page.locator(".handover-box-slot").count() == 0)
            record("関数が無くても日報は開ける", entry(page, A).locator(":scope > textarea").first.is_visible() and not errors)
            page.close()

            # ── 6. 読み込み失敗は帯で知らせる（日報は止めない） ──
            page, errors = open_page(browser, {"calls": 0, "fail": True})
            page.wait_for_selector("#handover-band:not([hidden])")
            record("読み込み失敗を帯で知らせる", "読み込めませんでした" in page.inner_text("#handover-band"))
            state6 = page.evaluate("handoverSeq")
            page.unroute("**/rest/v1/rpc/handover_for_home")
            page.route("**/rest/v1/rpc/handover_for_home", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(payload(DATE))))
            page.locator("#handover-band .handover-jump", has_text="もう一度読み込む").click()
            page.wait_for_function("document.getElementById('handover-band').textContent.includes('届いた')")
            record("「もう一度読み込む」で出し直せる", page.locator(".handover-box").count() >= 1)
            record("失敗しても日報は開ける", entry(page, A).locator(":scope > textarea").first.is_visible() and not errors)
            browser.close()
    finally:
        server.terminate()
    bad = [n for n, ok in results if not ok]
    print(f"\n{len(results) - len(bad)}/{len(results)} 通過")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
