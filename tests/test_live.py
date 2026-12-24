#!/usr/bin/env python3
"""Live smoke + real-OCR + Pro test for TextOrbit on GitHub Pages.

Runs real English, Korean and 2-page scanned PDF OCR against
https://textorbit.runlocaltools.com/ in headless Chromium and verifies:

  * pages/assets served with HTTP 200 (home, 8 long-tail SEO pages, consent.js, GSC file)
  * GA4 + Consent Mode v2 banner (Decline), GA events pushed to dataLayer
  * real OCR text for English image, Korean+English image and a 2-page scanned PDF
  * copy + .txt download work live
  * Pro UI live: locked gate opens the modal; Gumroad license verify is mocked to activate
    Pro; searchable PDF (English / Korean / scanned PDF) read back with pdf.js;
    JSON export; batch OCR + ZIP (manifest, txt/md/json/searchable pdf)
  * only GET requests to textorbit.runlocaltools.com + cdn.jsdelivr.net (0 document uploads);
    POSTs only to GA collect and the mocked Gumroad license verify endpoint
  * zero JS / console errors and zero failed requests
  * no cookies while analytics consent is declined; only consent/license localStorage keys

Run:
    FONTCONFIG_FILE=/workspace/work/ocr-tool/tests_dev/fonts.conf \\
    LD_LIBRARY_PATH=/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu \\
    python3 tests/test_live.py
"""
import asyncio
import base64
import io
import json
import pathlib
import re
import sys
import time
import urllib.parse
import zipfile
import csv as csvmod

from playwright.async_api import async_playwright

BASE = "https://textorbit.runlocaltools.com/"
SITE = pathlib.Path(__file__).resolve().parent.parent
FIX = SITE / "tests" / "fixtures"
SHOTS = SITE.parent / "screenshots"
SHOTS.mkdir(parents=True, exist_ok=True)

ALLOWED_HOSTS = {
    "textorbit.runlocaltools.com", "cdn.jsdelivr.net",
    "www.googletagmanager.com", "googletagmanager.com",
    "www.google-analytics.com", "google-analytics.com",
    "region1.google-analytics.com", "analytics.google.com",
    "api.gumroad.com",
}
GA_SUFFIXES = ("google-analytics.com", "analytics.google.com")
GUMROAD_PRODUCT_ID = "4CqHMaAMf9tUBnldG-Sh3w=="
GUMROAD_VERIFY_URL = "https://api.gumroad.com/v2/licenses/verify"
GUMROAD_PRODUCT_URL = "https://2chil.gumroad.com/l/textorbit-pro"
GA_MEASUREMENT_ID = "G-QWVEWHZT72"
SEO_PAGES = [
    "image-to-text.html", "pdf-ocr-free.html", "screenshot-to-text.html", "scanned-pdf-to-text.html",
    "pdf-to-text.html", "korean-ocr.html", "japanese-ocr.html",
    "ocr-space-alternative.html",
]
HUB_LINKS = [
    "https://runlocaltools.com/",
    "https://snipbg.runlocaltools.com/",
    "https://signlane.runlocaltools.com/",
    "https://saveimageas.runlocaltools.com/",
    "https://gridtosheet.runlocaltools.com/",
]
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""), flush=True)
    return ok


def norm_en(t):
    return re.sub(r"\s+", " ", t or "").strip().casefold()


def has_en(t, p):
    return norm_en(p) in norm_en(t)


def norm_ko(t):
    return re.sub(r"[^0-9A-Za-z가-힣]", "", t or "").casefold()


def has_ko(t, p):
    return norm_ko(p) in norm_ko(t)


def is_ga_host(host):
    return any(host == s or host.endswith("." + s) or host.endswith(s) for s in GA_SUFFIXES)


async def editor_texts(page):
    return await page.eval_on_selector_all(".page-text", "els => els.map(e => e.value)")


async def reset_idle(page):
    if await page.locator("#btnNew").is_visible():
        await page.click("#btnNew")
    await page.wait_for_selector("#panelIdle.active", timeout=10000)


async def select_langs(page, primary, secondary=""):
    await page.select_option("#langPrimary", primary)
    await page.select_option("#langSecondary", secondary)


async def run_upload(page, path, timeout=180000):
    await page.set_input_files("#fileInput", str(path))
    await page.wait_for_selector("#panelProcessing.active, #panelResult.active, #panelError.active", timeout=20000)
    await page.wait_for_selector("#panelResult.active", timeout=timeout)


async def click_and_download_bytes(page, selector, timeout=90000):
    async with page.expect_download(timeout=timeout) as dl_info:
        await page.click(selector)
    dl = await dl_info.value
    path = await dl.path()
    return dl.suggested_filename, pathlib.Path(path).read_bytes()


async def read_pdf_text(page, pdf_bytes):
    res = await page.evaluate(
        """async (b64) => {
          const bin = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
          const pdfjs = await import('/assets/vendor/pdf.min.mjs');
          pdfjs.GlobalWorkerOptions.workerSrc = 'https://textorbit.runlocaltools.com/assets/vendor/pdf.worker.min.mjs';
          const doc = await pdfjs.getDocument({ data: bin }).promise;
          const texts = [];
          for (let i = 1; i <= doc.numPages; i++) {
            const tc = await (await doc.getPage(i)).getTextContent();
            texts.push(tc.items.map(it => it.str).join(' '));
          }
          const n = doc.numPages;
          await doc.destroy();
          return { pages: n, texts };
        }""",
        base64.b64encode(pdf_bytes).decode("ascii"),
    )
    return res


async def ga_events(page):
    return await page.evaluate(
        "() => (window.dataLayer || []).filter(a => a[0] === 'event').map(a => ({name: a[1], params: a[2] || {}}))"
    )


async def ga_consent_entries(page):
    return await page.evaluate(
        """() => (window.dataLayer || []).map(a => Array.from(a).map(x => {
             if (x instanceof Date) return 'DATE';
             if (x && typeof x === 'object') return Object.assign({}, x);
             return x;
           }))"""
    )


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx = await browser.new_context(
            viewport={"width": 1360, "height": 950},
            permissions=["clipboard-read", "clipboard-write"],
        )
        page = await ctx.new_page()

        requests, console_errors, page_errors, failed = [], [], [], []
        page.on("request", lambda r: requests.append({"method": r.method, "url": r.url, "post": r.post_data}))
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        page.on("requestfailed", lambda r: failed.append(f"{r.method} {r.url} {r.failure}"))

        # ---------- HTTP status of live pages/assets ----------
        print("\n[live: HTTP status]", flush=True)
        for path in [
            "", "faq.html", "about.html", "privacy.html", "404.html",
            "robots.txt", "sitemap.xml", "assets/app.js", "assets/style.css", "assets/consent.js",
            "assets/favicon.svg", "assets/og-image.png", "google3191348b2681486b.html",
            "assets/vendor/pdf.min.mjs", "assets/vendor/pdf.worker.min.mjs",
        ] + SEO_PAGES + ["korean-ocr-online.html"]:
            r = await ctx.request.get(BASE + path)
            check(f"live GET /{path} → 200", r.status == 200, f"status={r.status}")
            await r.dispose()

        robots = await (await ctx.request.get(BASE + "robots.txt")).text()
        check("live robots.txt points to the live sitemap",
              "Allow: /" in robots and "https://textorbit.runlocaltools.com/sitemap.xml" in robots)
        sitemap = await (await ctx.request.get(BASE + "sitemap.xml")).text()
        check("live sitemap.xml lists home + 8 long-tail + faq/about/privacy (12 URLs)",
              sitemap.count("<loc>") == 12 and "https://textorbit.runlocaltools.com/</loc>" in sitemap
              and all(f"https://textorbit.runlocaltools.com/{s}</loc>" in sitemap for s in SEO_PAGES)
              and "korean-ocr-online" not in sitemap,
              f"{sitemap.count('<loc>')} urls")
        for pg in ["", "faq.html", "about.html", "privacy.html", "404.html", "korean-ocr-online.html"] + SEO_PAGES:
            pg_txt = await (await ctx.request.get(BASE + pg)).text()
            check(f"live footer hub links on /{pg} (RunLocalTools + 4 sister tools)",
                  all(u in pg_txt for u in HUB_LINKS), str([u for u in HUB_LINKS if u not in pg_txt]))
        redir = await (await ctx.request.get(BASE + "korean-ocr-online.html")).text()
        check("live korean-ocr-online.html redirects (noindex -> korean-ocr.html)",
              'rel="canonical" href="https://textorbit.runlocaltools.com/korean-ocr.html"' in redir
              and 'name="robots" content="noindex, follow"' in redir)
        home_html = await (await ctx.request.get(BASE)).text()
        check("live HTML has canonical, OG image, WebApplication + FAQPage JSON-LD",
              'rel="canonical" href="https://textorbit.runlocaltools.com/"' in home_html
              and "https://textorbit.runlocaltools.com/assets/og-image.png" in home_html
              and "WebApplication" in home_html and "FAQPage" in home_html)
        check("live HTML carries Consent Mode v2 + GA4 G-QWVEWHZT72 + consent.js, no ad scripts",
              home_html.count(GA_MEASUREMENT_ID) >= 2 and "'consent', 'default'" in home_html
              and 'src="assets/consent.js"' in home_html
              and all(x not in home_html.lower() for x in ["doubleclick", "adsbygoogle", "facebook.net"]))
        vr = await ctx.request.get(BASE + "google3191348b2681486b.html")
        check("live Google Search Console verification file served",
              vr.status == 200 and "google-site-verification: google3191348b2681486b.html" in (await vr.text()), f"status={vr.status}")
        sem = await ctx.request.get(BASE + "image-to-text.html")
        seo_txt = await sem.text()
        check("live SEO page image-to-text.html has canonical, FAQPage JSON-LD and GA snippet",
              sem.status == 200 and 'rel="canonical" href="https://textorbit.runlocaltools.com/image-to-text.html"' in seo_txt
              and "FAQPage" in seo_txt and GA_MEASUREMENT_ID in seo_txt and "assets/consent.js" in seo_txt)

        # ---------- Load home ----------
        print("\n[live: landing + consent]", flush=True)
        resp = await page.goto(BASE, wait_until="domcontentloaded", timeout=60000)
        check("live home page HTTP 200", resp is not None and resp.status == 200, f"status={resp.status if resp else None}")
        await page.wait_for_function("window.__TEXTORBIT__ && window.__TEXTORBIT__.ready", timeout=30000)
        check("live page title mentions TextOrbit", "TextOrbit" in await page.title(), await page.title())
        hero = await page.locator(".hero").inner_text()
        check("live trust messages present",
              all(x in hero for x in ["No Uploads", "100% On-Device", "Free & Unlimited", "Commercial Use OK"]))
        check("live language picker has 102 languages",
              await page.locator("#langPrimary option").count() == 102)
        check("live app.js hook present", await page.evaluate("window.__TEXTORBIT__.name") == "TextOrbit")
        check("live app version is 1.2.0", await page.evaluate("window.__TEXTORBIT__.version") == "1.2.0")

        await page.wait_for_function("() => typeof window.gtag === 'function'", timeout=10000)
        dl0 = await ga_consent_entries(page)
        default_entry = next((e for e in dl0 if len(e) >= 3 and e[0] == "consent" and e[1] == "default"), None)
        check("live Consent Mode v2 default is denied before config",
              bool(default_entry) and default_entry[2].get("analytics_storage") == "denied" and default_entry[2].get("ad_storage") == "denied",
              json.dumps(default_entry[2] if default_entry else None))
        config_entry = next((e for e in dl0 if len(e) >= 2 and e[0] == "config"), None)
        check("live GA4 configured with G-QWVEWHZT72", bool(config_entry) and config_entry[1] == GA_MEASUREMENT_ID, str(config_entry))
        check("live cookie banner shown on first visit", await page.is_visible("#cookie-banner"))
        await page.click('[data-consent-choice="denied"]')
        await page.wait_for_function("() => document.getElementById('cookie-banner').hidden", timeout=5000)
        check("live Decline stores denied choice", await page.evaluate("localStorage.getItem('textorbit_consent')") == "denied")
        check("live footer Cookie settings button present", await page.locator(".site-footer [data-cookie-settings]").count() == 1)

        # ---------- English image ----------
        print("\n[live: English image OCR]", flush=True)
        await select_langs(page, "eng", "")
        t0 = time.time()
        await run_upload(page, FIX / "sample-en.png")
        print(f"  (live English OCR took {time.time() - t0:.1f}s)", flush=True)
        text = (await editor_texts(page))[0]
        for phrase in ["INVOICE", "Invoice No: 2026-128", "Total amount: $148.50", "Thank you for your business."]:
            check(f"live English OCR contains '{phrase}'", has_en(text, phrase))
        badges = await page.eval_on_selector_all(".page-badge", "els => els.map(e => e.textContent.trim())")
        conf = int(re.search(r"(\d+)%", badges[0]).group(1)) if badges and re.search(r"(\d+)%", badges[0]) else 0
        check("live English OCR confidence ≥ 85%", conf >= 85, badges[0] if badges else "")

        await page.click("#btnCopy")
        await page.wait_for_timeout(300)
        clip = await page.evaluate("navigator.clipboard.readText()")
        check("live Copy text works", has_en(clip, "Invoice No: 2026-128"))

        async with page.expect_download(timeout=20000) as dl_info:
            await page.click("#btnTxt")
        dl = await dl_info.value
        content = pathlib.Path(await dl.path()).read_text(encoding="utf-8")
        check("live .txt download works", dl.suggested_filename == "sample-en-ocr.txt" and has_en(content, "Total amount: $148.50"),
              dl.suggested_filename)

        # ---------- Pro gate live (locked) ----------
        print("\n[live: Pro gate + mocked license activation]", flush=True)
        check("live Pro is locked by default", await page.evaluate("window.__TEXTORBIT__.pro.active") is False)
        check("live Pro section shows real Gumroad buy link ($9)",
              await page.get_attribute("#proBuyBtn", "href") == GUMROAD_PRODUCT_URL and "$9" in (await page.inner_text("#proBuyBtn")))
        await page.click("#btnPdf")
        await page.wait_for_function("() => !document.getElementById('proModal').hidden", timeout=5000)
        check("live locked Searchable PDF button opens the Pro modal",
              await page.is_visible("#proModal") and await page.get_attribute("#modalBuyBtn", "href") == GUMROAD_PRODUCT_URL)
        ev_modal = await ga_events(page)
        check("live pro_cta_click fires when a gated Pro feature opens the modal",
              any(e["name"] == "pro_cta_click" and (e.get("params") or {}).get("cta") == "gate" for e in ev_modal),
              str([e for e in ev_modal if e["name"] == "pro_cta_click"]))
        await page.screenshot(path=str(SHOTS / "live-pro-modal.png"))

        verify_calls = []

        async def handle_verify(route):
            body = route.request.post_data or ""
            verify_calls.append((route.request.method, body))
            if "LIVE-TEST-KEY-1234" in body:
                await route.fulfill(status=200, content_type="application/json", body=json.dumps({
                    "success": True,
                    "purchase": {"product_id": GUMROAD_PRODUCT_ID, "license_key": "LIVE-TEST-KEY-1234",
                                 "email": "buyer@example.com", "refunded": False, "chargebacked": False,
                                 "disputed": False, "product_name": "TextOrbit Pro — Lifetime License"},
                }))
            else:
                await route.fulfill(status=200, content_type="application/json", body=json.dumps(
                    {"success": False, "message": "That license does not exist for the provided product."}))

        await page.route(GUMROAD_VERIFY_URL, handle_verify)
        await page.fill("#licenseKeyInput", "WRONG-KEY-0000")
        await page.click("#btnActivate")
        await page.wait_for_function("() => document.getElementById('licenseStatus').classList.contains('is-error')", timeout=10000)
        check("live invalid key rejected and stays locked",
              "recognized" in (await page.inner_text("#licenseStatus")) and await page.evaluate("window.__TEXTORBIT__.pro.active") is False)
        body = verify_calls[-1][1] if verify_calls else ""
        check("live verify posts product_id + key to Gumroad API",
              bool(verify_calls) and "product_id=4CqHMaAMf9tUBnldG-Sh3w%3D%3D" in body and "license_key=WRONG-KEY-0000" in body, body[:130])
        await page.fill("#licenseKeyInput", "LIVE-TEST-KEY-1234")
        await page.click("#btnActivate")
        await page.wait_for_function("() => window.__TEXTORBIT__.pro.active === true", timeout=10000)
        check("live valid mocked license activates Pro", "unlocked" in (await page.inner_text("#licenseStatus")).lower())
        check("live license persisted in localStorage",
              GUMROAD_PRODUCT_ID in (await page.evaluate("localStorage.getItem('textorbit_pro_license')") or ""))
        await page.click("#btnProClose")
        await page.wait_for_function("() => document.getElementById('proModal').hidden", timeout=5000)

        # ---------- Pro exports live on the English result ----------
        print("\n[live: searchable PDF + JSON export]", flush=True)
        fname, pdf_bytes = await click_and_download_bytes(page, "#btnPdf", timeout=120000)
        check("live searchable PDF filename", fname == "sample-en-searchable.pdf", fname)
        (SHOTS / "live-searchable-en.pdf").write_bytes(pdf_bytes)
        res = await read_pdf_text(page, pdf_bytes)
        check("live searchable PDF text layer contains the invoice text",
              res["pages"] == 1 and has_en(res["texts"][0], "Invoice No: 2026-128") and has_en(res["texts"][0], "Total amount: $148.50"),
              f"pages={res['pages']} len={len(pdf_bytes)}")
        fname_json, json_bytes = await click_and_download_bytes(page, "#btnJson")
        jd = json.loads(json_bytes.decode("utf-8"))
        check("live JSON export has metadata, text and line boxes",
              fname_json == "sample-en-ocr.json" and jd.get("app") == "TextOrbit" and jd.get("file") == "sample-en.png"
              and len(jd["pages"][0].get("lines", [])) >= 5)
        fname_csv, csv_bytes = await click_and_download_bytes(page, "#btnCsv")
        csv_rows = list(csvmod.DictReader(io.StringIO(csv_bytes.decode("utf-8-sig"))))
        check("live CSV export filename and columns",
              fname_csv == "sample-en-ocr.csv" and csv_rows
              and list(csv_rows[0].keys()) == ["file", "page", "line", "source", "words", "confidence", "x0", "y0", "x1", "y1", "text"],
              f"rows={len(csv_rows)} cols={list(csv_rows[0].keys()) if csv_rows else []}")
        check("live CSV export has page, words, confidence and invoice text",
              len(csv_rows) >= 5 and all(int(r["words"]) >= 1 and float(r["confidence"]) >= 80 for r in csv_rows)
              and any(has_en(r["text"], "Invoice No: 2026-128") for r in csv_rows),
              str(csv_rows[0] if csv_rows else ""))

        # ---------- Korean + English image ----------
        print("\n[live: Korean + English image OCR]", flush=True)
        await reset_idle(page)
        await select_langs(page, "kor", "eng")
        t0 = time.time()
        await run_upload(page, FIX / "sample-ko.png")
        print(f"  (live Korean OCR took {time.time() - t0:.1f}s)", flush=True)
        meta = await page.locator("#resultMeta").inner_text()
        check("live Korean meta shows Korean + English", "Korean + English" in meta and "sample-ko.png" in meta, meta)
        text_ko = (await editor_texts(page))[0]
        for phrase in [
            "한글 인식 테스트 문서입니다.",
            "서울특별시 강남구 테헤란로 123",
            "주문 번호: 2026-0042",
            "이미지를 텍스트로 변환합니다.",
            "업로드 없이 브라우저에서 처리됩니다.",
            "오늘 날짜는 2026년 12월 20일입니다.",
        ]:
            check(f"live Korean OCR contains '{phrase}'", has_ko(text_ko, phrase))
        badges = await page.eval_on_selector_all(".page-badge", "els => els.map(e => e.textContent.trim())")
        conf = int(re.search(r"(\d+)%", badges[0]).group(1)) if badges and re.search(r"(\d+)%", badges[0]) else 0
        check("live Korean OCR confidence ≥ 85%", conf >= 85, badges[0] if badges else "")

        await page.evaluate(
            """() => { const t = document.getElementById('toast'); if (t) t.classList.remove('show');
                 const tool = document.querySelector('#tool'); if (tool) window.scrollTo(0, Math.max(0, tool.getBoundingClientRect().top + window.scrollY - 76)); }"""
        )
        await page.wait_for_timeout(250)
        await page.screenshot(path=str(SHOTS / "live-result-ko.png"))

        fname_ko, pdf_ko = await click_and_download_bytes(page, "#btnPdf", timeout=120000)
        check("live Korean searchable PDF filename", fname_ko == "sample-ko-searchable.pdf", fname_ko)
        (SHOTS / "live-searchable-ko.pdf").write_bytes(pdf_ko)
        res_ko = await read_pdf_text(page, pdf_ko)
        check("live Korean searchable PDF text layer readable",
              has_ko(res_ko["texts"][0], "한글 인식 테스트 문서입니다.") and has_ko(res_ko["texts"][0], "서울특별시 강남구 테헤란로 123"),
              res_ko["texts"][0][:70])

        # ---------- 2-page scanned PDF ----------
        print("\n[live: 2-page scanned PDF OCR]", flush=True)
        await reset_idle(page)
        await select_langs(page, "eng", "kor")
        t0 = time.time()
        await run_upload(page, FIX / "sample-scan.pdf")
        print(f"  (live PDF OCR took {time.time() - t0:.1f}s)", flush=True)
        texts = await editor_texts(page)
        check("live PDF produced 2 page cards", len(texts) == 2, f"{len(texts)} cards")
        p1 = texts[0] if texts else ""
        p2 = texts[1] if len(texts) > 1 else ""
        for phrase in ["QUARTERLY REPORT", "Revenue: $42,000", "Read every page on your device."]:
            check(f"live PDF page 1 contains '{phrase}'", has_en(p1, phrase))
        for phrase in ["분기 보고서 요약", "매출: 42,000,000원", "모든 문서는 기기 안에서 안전하게 처리됩니다."]:
            check(f"live PDF page 2 contains '{phrase}'", has_ko(p2, phrase))
        meta = await page.locator("#resultMeta").inner_text()
        check("live PDF meta shows 2 pages", "sample-scan.pdf" in meta and "2 pages" in meta, meta)
        badges = await page.eval_on_selector_all(".page-badge", "els => els.map(e => e.textContent.trim())")
        check("live PDF both pages OCR with confidence ≥ 85%",
              len(badges) == 2 and all(int(re.search(r"(\d+)%", b).group(1)) >= 85 for b in badges if re.search(r"(\d+)%", b)),
              " | ".join(badges))

        await page.evaluate(
            """() => { const t = document.getElementById('toast'); if (t) t.classList.remove('show');
                 const tool = document.querySelector('#tool'); if (tool) window.scrollTo(0, Math.max(0, tool.getBoundingClientRect().top + window.scrollY - 76)); }"""
        )
        await page.wait_for_timeout(250)
        await page.screenshot(path=str(SHOTS / "live-result-pdf.png"))

        fname_pdf, pdf_scan = await click_and_download_bytes(page, "#btnPdf", timeout=180000)
        check("live scanned PDF searchable export filename", fname_pdf == "sample-scan-searchable.pdf", fname_pdf)
        (SHOTS / "live-searchable-scan.pdf").write_bytes(pdf_scan)
        res_scan = await read_pdf_text(page, pdf_scan)
        check("live scanned PDF searchable export keeps 2 pages with English + Korean text layers",
              res_scan["pages"] == 2 and has_en(res_scan["texts"][0], "QUARTERLY REPORT")
              and has_ko(res_scan["texts"][1], "분기 보고서 요약"),
              f"pages={res_scan['pages']}")

        # ---------- Batch OCR + ZIP live ----------
        print("\n[live: batch OCR + ZIP]", flush=True)
        await page.click("#tabBatch")
        check("live batch tab unlocks and shows the batch app", await page.is_visible("#batchApp"))
        await select_langs(page, "eng", "kor")
        await page.set_input_files("#batchInput", [str(FIX / "sample-en.png"), str(FIX / "sample-ko.png")])
        await page.wait_for_function("() => window.__TEXTORBIT__.batch.items.length === 2", timeout=10000)
        await page.click("#btnBatchStart")
        await page.wait_for_function("() => window.__TEXTORBIT__.batch.running === true", timeout=10000)
        await page.wait_for_function(
            "() => window.__TEXTORBIT__.batch.running === false && window.__TEXTORBIT__.batch.items.every(it => it.status === 'done' || it.status === 'error')",
            timeout=240000,
        )
        statuses = await page.evaluate("() => window.__TEXTORBIT__.batch.items.map(it => it.status)")
        check("live batch items finished as done", statuses == ["done", "done"], str(statuses))
        await page.screenshot(path=str(SHOTS / "live-batch-done.png"))
        fname_zip, zip_bytes = await click_and_download_bytes(page, "#btnBatchZip", timeout=180000)
        check("live batch ZIP filename", fname_zip == "textorbit-batch.zip", fname_zip)
        (SHOTS / "live-batch.zip").write_bytes(zip_bytes)
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
        names = sorted(zf.namelist())
        expected = ["index.md", "manifest.json", "sample-en-searchable.pdf", "sample-en.csv", "sample-en.json", "sample-en.md", "sample-en.txt",
                    "sample-ko-searchable.pdf", "sample-ko.csv", "sample-ko.json", "sample-ko.md", "sample-ko.txt"]
        check("live ZIP holds index.md, manifest.json and .txt/.md/.json/.csv/-searchable.pdf per file", names == expected, str(names))
        check("live ZIP passes CRC check", zf.testzip() is None)
        check("live ZIP sample-en.txt + sample-ko.txt carry the OCR text",
              has_en(zf.read("sample-en.txt").decode("utf-8"), "Invoice No: 2026-128")
              and has_ko(zf.read("sample-ko.txt").decode("utf-8"), "한글 인식 테스트 문서입니다."))
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        check("live manifest.json lists 2 files with searchable PDFs and CSV output",
              len(manifest.get("files", [])) == 2 and all(f["searchablePdf"] == "included" and f["outputs"].count(next(o for o in f["outputs"] if o.endswith(".csv"))) == 1 for f in manifest["files"]))
        res_zip_ko = await read_pdf_text(page, zf.read("sample-ko-searchable.pdf"))
        check("live ZIP sample-ko-searchable.pdf Korean text layer readable",
              has_ko(" ".join(res_zip_ko["texts"]), "한글 인식 테스트 문서입니다."))
        ev = await ga_events(page)
        ev_names = {e["name"] for e in ev}
        check("live GA4 events collected (ocr, copy, downloads, text_export, pro_cta_click, pro, batch, zip)",
              {"ocr_start", "ocr_complete", "copy_text", "download_txt", "text_export", "pro_cta_click", "pro_gate_click", "pro_activate",
               "searchable_pdf_download", "json_download", "csv_download", "batch_start", "batch_complete", "zip_download"} <= ev_names,
              str(sorted(ev_names)))
        await page.click("#btnBatchClear")
        await page.click("#tabSingle")

        # ---------- Network / error audit ----------
        print("\n[live: network & error audit]", flush=True)
        methods = sorted(set(r["method"] for r in requests))
        non_ga_writes = [
            (r["method"], r["url"]) for r in requests
            if r["method"] not in ("GET", "HEAD", "OPTIONS")
            and not is_ga_host(urllib.parse.urlparse(r["url"]).hostname or "")
            and not (r["method"] == "POST" and r["url"].split("?")[0] == GUMROAD_VERIFY_URL)
        ]
        check("live: no document upload requests (only GA collect + mocked license verify POSTs)",
              not non_ga_writes, f"methods={methods} other={non_ga_writes[:2]}")
        http_requests = [r for r in requests if r["url"].startswith("http")]
        hosts = sorted(set(r["url"].split("/")[2] for r in http_requests))
        check("live: only textorbit.runlocaltools.com, cdn.jsdelivr.net, Google Analytics and mocked Gumroad verify contacted",
              set(hosts) <= ALLOWED_HOSTS and "textorbit.runlocaltools.com" in hosts, str(hosts))
        gumroad_reqs = [(r["method"], r["url"]) for r in requests if "api.gumroad.com" in r["url"]]
        check("live: Gumroad API contacted only via the mocked license verify endpoint",
              all(m == "POST" and u.split("?")[0] == GUMROAD_VERIFY_URL for m, u in gumroad_reqs) and len(gumroad_reqs) == 2,
              f"{len(gumroad_reqs)} requests")
        check("live: app assets served from textorbit.runlocaltools.com",
              any(r["url"].startswith(BASE + "assets/app.js") for r in requests))
        check("live: Tesseract engine + language packs came from jsDelivr",
              any("tesseract.js@7.0.0/dist/tesseract.min.js" in r["url"] for r in requests)
              and any("@tesseract.js-data/eng/" in r["url"] for r in requests)
              and any("@tesseract.js-data/kor/" in r["url"] for r in requests))
        check("live: pdf.js worker served from textorbit.runlocaltools.com",
              any(r["url"].startswith(BASE) and "pdf.worker.min.mjs" in r["url"] for r in requests))
        check("live: pdf-lib + fontkit + NanumGothic font loaded from jsDelivr for searchable PDF",
              any("pdf-lib@1.17.1" in r["url"] for r in requests)
              and any("@pdf-lib/fontkit@1.1.1" in r["url"] for r in requests)
              and any("nanumgothic" in r["url"].lower() for r in requests))
        leaked = [r["url"] for r in requests if any(k in r["url"] for k in ["sample-en", "sample-ko", "sample-scan", "sample-wrap", "pasted-image"])]
        check("live: no uploaded file name appeared in any request", not leaked, str(leaked[:3]))
        check("live: zero page errors", not page_errors, str(page_errors[:3]))
        check("live: zero console errors", not console_errors, str(console_errors[:3]))
        net_failed = [f for f in failed if not any(g in f for g in ("google-analytics.com", "analytics.google.com"))]
        check("live: zero failed requests (ignoring GA collect aborts on navigation)", not net_failed, str(net_failed[:3]))
        cookies = await ctx.cookies()
        check("live: no cookies set while analytics consent is declined", not cookies, str(cookies))
        storage = await page.evaluate("() => ({ l: Object.keys(localStorage), s: Object.keys(sessionStorage) })")
        check("live: only consent + Pro license keys in localStorage",
              set(storage["l"]) <= {"textorbit_consent", "textorbit_pro_license"}
              and "textorbit_consent" in storage["l"] and storage["s"] == [], str(storage))

        await browser.close()

    passed = sum(1 for _, ok, _ in results if ok)
    bad = [(n, d) for n, ok, d in results if not ok]
    print(f"\n{'=' * 60}\n{passed}/{len(results)} live checks passed", flush=True)
    if bad:
        print("FAILED:")
        for n, d in bad:
            print(" -", n, "—", d)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
