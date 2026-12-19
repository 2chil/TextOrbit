#!/usr/bin/env python3
"""Live smoke + real-OCR test for TextOrbit on GitHub Pages.

Runs real English, Korean and 2-page scanned PDF OCR against
https://2chil.github.io/TextOrbit/ in headless Chromium and verifies:

  * pages/assets served with HTTP 200
  * real OCR text for English image, Korean+English image and a 2-page scanned PDF
  * copy + .txt download work live
  * only GET requests to 2chil.github.io + cdn.jsdelivr.net (0 uploads)
  * zero JS / console errors and zero failed requests
  * no cookies or localStorage tracking keys

Run:
    FONTCONFIG_FILE=/workspace/work/ocr-tool/tests_dev/fonts.conf \
    LD_LIBRARY_PATH=/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu \
    python3 tests/test_live.py
"""
import asyncio
import pathlib
import re
import sys
import time

from playwright.async_api import async_playwright

BASE = "https://2chil.github.io/TextOrbit/"
SITE = pathlib.Path(__file__).resolve().parent.parent
FIX = SITE / "tests" / "fixtures"
SHOTS = SITE.parent / "screenshots"
SHOTS.mkdir(parents=True, exist_ok=True)

ALLOWED_HOSTS = {"2chil.github.io", "cdn.jsdelivr.net"}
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
            "robots.txt", "sitemap.xml", "assets/app.js", "assets/style.css",
            "assets/favicon.svg", "assets/og-image.png",
            "assets/vendor/pdf.min.mjs", "assets/vendor/pdf.worker.min.mjs",
        ]:
            r = await ctx.request.get(BASE + path)
            check(f"live GET /{path} → 200", r.status == 200, f"status={r.status}")
            await r.dispose()

        robots = await (await ctx.request.get(BASE + "robots.txt")).text()
        check("live robots.txt points to the live sitemap",
              "Allow: /" in robots and "https://2chil.github.io/TextOrbit/sitemap.xml" in robots)
        sitemap = await (await ctx.request.get(BASE + "sitemap.xml")).text()
        check("live sitemap.xml lists the 4 live URLs",
              sitemap.count("<loc>") == 4 and "https://2chil.github.io/TextOrbit/</loc>" in sitemap)
        home_html = await (await ctx.request.get(BASE)).text()
        check("live HTML has canonical, OG image, WebApplication + FAQPage JSON-LD",
              'rel="canonical" href="https://2chil.github.io/TextOrbit/"' in home_html
              and "https://2chil.github.io/TextOrbit/assets/og-image.png" in home_html
              and "WebApplication" in home_html and "FAQPage" in home_html)
        check("live HTML has no analytics/ad scripts",
              all(x not in home_html.lower() for x in ["googletagmanager", "google-analytics", "adsbygoogle"]))

        # ---------- Load home ----------
        print("\n[live: landing]", flush=True)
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

        # ---------- Network / error audit ----------
        print("\n[live: network & error audit]", flush=True)
        methods = sorted(set(r["method"] for r in requests))
        check("live: every request was a GET (0 uploads)", methods == ["GET"], str(methods))
        check("live: no request carried a body", all(r["post"] is None for r in requests))
        http_requests = [r for r in requests if r["url"].startswith("http")]
        hosts = sorted(set(r["url"].split("/")[2] for r in http_requests))
        check("live: only 2chil.github.io and cdn.jsdelivr.net were contacted",
              set(hosts) <= ALLOWED_HOSTS and "2chil.github.io" in hosts, str(hosts))
        check("live: app assets served from 2chil.github.io",
              any(r["url"].startswith(BASE + "assets/app.js") for r in requests))
        check("live: Tesseract engine + language packs came from jsDelivr",
              any("tesseract.js@7.0.0/dist/tesseract.min.js" in r["url"] for r in requests)
              and any("@tesseract.js-data/eng/" in r["url"] for r in requests)
              and any("@tesseract.js-data/kor/" in r["url"] for r in requests))
        check("live: pdf.js worker served from 2chil.github.io",
              any(r["url"].startswith(BASE) and "pdf.worker.min.mjs" in r["url"] for r in requests))
        leaked = [r["url"] for r in requests if any(k in r["url"] for k in ["sample-en", "sample-ko", "sample-scan", "pasted-image"])]
        check("live: no uploaded file name appeared in any request", not leaked, str(leaked[:3]))
        check("live: zero page errors", not page_errors, str(page_errors[:3]))
        check("live: zero console errors", not console_errors, str(console_errors[:3]))
        check("live: zero failed requests", not failed, str(failed[:3]))
        check("live: no cookies", not await ctx.cookies())
        storage = await page.evaluate("() => ({ l: Object.keys(localStorage), s: Object.keys(sessionStorage) })")
        check("live: no localStorage/sessionStorage tracking keys", storage["l"] == [] and storage["s"] == [], str(storage))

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
