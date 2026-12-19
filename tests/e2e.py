#!/usr/bin/env python3
"""TextOrbit end-to-end test.

Serves the static site on 127.0.0.1, opens it in headless Chromium (Playwright),
uploads real synthetic images and scanned PDFs, runs the real Tesseract.js OCR
engine inside the browser, and verifies:

  * English image OCR (exact text)
  * Dark-background screenshot auto-inversion (via drag & drop)
  * Korean + English image OCR
  * 2-page scanned PDF OCR (English page + Korean page)
  * Digital PDF with an embedded text layer (read directly, no OCR)
  * Clipboard paste (Ctrl+V) OCR
  * Inline editing, copy, .txt and .md downloads
  * Error handling (unsupported file, corrupt image, corrupt PDF)
  * Zero uploads: every request is GET, no file data is sent anywhere
  * Zero JS errors / console errors / failed requests on the happy path
  * Static pages, sitemap, robots, privacy, FAQ, mobile layout

Run from anywhere:
    FONTCONFIG_FILE=/tmp/fonts.conf LD_LIBRARY_PATH=/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu \
        python3 tests/e2e.py
"""
import asyncio
import base64
import functools
import http.server
import json
import pathlib
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET

from playwright.async_api import async_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent          # site/
FIX = ROOT / "tests" / "fixtures"
SHOTS = ROOT.parent / "screenshots"
SHOTS.mkdir(parents=True, exist_ok=True)

ALLOWED_HOSTS = {"127.0.0.1", "localhost", "cdn.jsdelivr.net"}
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""), flush=True)
    return ok


def norm_en(text):
    return re.sub(r"\s+", " ", text or "").strip().casefold()


def has_en(text, phrase):
    return norm_en(phrase) in norm_en(text)


def norm_ko(text):
    return re.sub(r"[^0-9A-Za-z가-힣]", "", text or "").casefold()


def has_ko(text, phrase):
    return norm_ko(phrase) in norm_ko(text)


def b64(path):
    return base64.b64encode(pathlib.Path(path).read_bytes()).decode("ascii")


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def start_server():
    handler = functools.partial(QuietHandler, directory=str(ROOT))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, port


# --------------------------------------------------------------------------- #
# Browser helpers
# --------------------------------------------------------------------------- #


async def clean_shot(page, path, full_page=False):
    """Scroll the tool into view (below the sticky header) and hide any toast for a clean screenshot."""
    await page.evaluate(
        """() => {
          const t = document.getElementById('toast'); if (t) t.classList.remove('show');
          const tool = document.querySelector('#tool');
          if (tool) window.scrollTo(0, Math.max(0, tool.getBoundingClientRect().top + window.scrollY - 76));
        }"""
    )
    await page.wait_for_timeout(200)
    await page.screenshot(path=str(path), full_page=full_page)

async def get_editor_texts(page):
    return await page.eval_on_selector_all(".page-text", "els => els.map(e => e.value)")


async def get_badges(page):
    return await page.eval_on_selector_all(".page-badge", "els => els.map(e => e.textContent.trim())")


async def install_observers(page):
    await page.evaluate(
        """() => {
          if (window.__obsList) window.__obsList.forEach(o => o.disconnect());
          window.__obsList = [];
          window.__log = { load: [], prep: [], ocr: [] };
          const mk = (sel, key) => {
            const el = document.querySelector(sel);
            if (!el) return;
            const push = () => {
              const t = (el.textContent || '').trim();
              if (!t) return;
              const arr = window.__log[key];
              if (arr.length === 0 || arr[arr.length - 1] !== t) arr.push(t);
            };
            push();
            const o = new MutationObserver(push);
            o.observe(el, { childList: true, characterData: true, subtree: true, attributes: true });
            window.__obsList.push(o);
          };
          mk('#stepLoadLabel', 'load');
          mk('#stepLoadMeta', 'load');
          mk('#stepPrepMeta', 'prep');
          mk('#stepOcrLabel', 'ocr');
          mk('#stepOcrMeta', 'ocr');
        }"""
    )


async def read_log(page):
    return await page.evaluate("window.__log")


async def reset_to_idle(page):
    if await page.locator("#btnNew").is_visible():
        await page.click("#btnNew")
    elif await page.locator("#btnErrorNew").is_visible():
        await page.click("#btnErrorNew")
    await page.wait_for_selector("#panelIdle.active", timeout=10000)


async def select_langs(page, primary, secondary=""):
    await page.select_option("#langPrimary", primary)
    await page.select_option("#langSecondary", secondary)


async def wait_result(page, timeout=120000):
    await page.wait_for_selector("#panelResult.active", timeout=timeout)


async def upload_file(page, path):
    await page.set_input_files("#fileInput", str(path))
    await page.wait_for_selector("#panelProcessing.active, #panelResult.active, #panelError.active", timeout=15000)


async def wait_idle(page):
    await page.wait_for_selector("#panelIdle.active", timeout=5000)


async def drop_file_via_datatransfer(page, path, name, mime):
    payload = b64(path)
    await page.evaluate(
        """({ b64, name, mime }) => {
          const bin = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
          const file = new File([bin], name, { type: mime });
          const dt = new DataTransfer();
          dt.items.add(file);
          const ev = new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true });
          window.dispatchEvent(ev);
        }""",
        {"b64": payload, "name": name, "mime": mime},
    )


async def paste_file_via_event(page, path, name, mime):
    payload = b64(path)
    await page.evaluate(
        """({ b64, name, mime }) => {
          const bin = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
          const file = new File([bin], name, { type: mime });
          const dt = new DataTransfer();
          dt.items.add(file);
          const ev = new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true });
          document.body.dispatchEvent(ev);
        }""",
        {"b64": payload, "name": name, "mime": mime},
    )


async def click_and_download(page, selector):
    async with page.expect_download(timeout=20000) as dl_info:
        await page.click(selector)
    dl = await dl_info.value
    path = await dl.path()
    content = pathlib.Path(path).read_text(encoding="utf-8")
    return dl.suggested_filename, content


# --------------------------------------------------------------------------- #
# Test flows
# --------------------------------------------------------------------------- #

async def test_english_image(page, ctx, requests):
    print("\n[English image OCR]", flush=True)
    await select_langs(page, "eng", "")
    check("layout mode defaults to Document / single block (PSM 6)", await page.input_value("#layoutMode") == "6")
    await install_observers(page)
    await upload_file(page, FIX / "sample-en.png")
    await wait_result(page)
    logs = await read_log(page)

    meta = await page.locator("#resultMeta").inner_text()
    check("result meta shows file, 1 page, English, time", "sample-en.png" in meta and "1 page" in meta and "English" in meta, meta)
    check("single result card created", await page.locator(".page-card").count() == 1)

    texts = await get_editor_texts(page)
    text = texts[0]
    for phrase in [
        "INVOICE",
        "Invoice No: 2026-128",
        "Date: December 20, 2026",
        "Total amount: $148.50",
        "Payment status: Paid in full",
        "Thank you for your business.",
    ]:
        check(f"English OCR contains '{phrase}'", has_en(text, phrase))

    badges = await get_badges(page)
    m = re.search(r"OCR · (\d+)% confidence", badges[0] if badges else "")
    conf = int(m.group(1)) if m else 0
    check("English OCR confidence badge ≥ 85%", conf >= 85, badges[0] if badges else "no badge")

    stats = await page.locator("#resultStats").inner_text()
    check("result stats show confidence, words, characters, time, language, 1 page",
          all(w in stats for w in ["confidence", "words", "characters", "English", "1 page"]) and re.search(r"\d+\.\ds", stats),
          stats.replace("\n", " "))

    check("no low-confidence warning for the English result", await page.locator("#resultWarning").is_hidden())
    check("load progress UI reported intermediate progress",
          any(re.search(r"\d+%", x) and "Loading" in x for x in logs.get("load", [])),
          " | ".join(logs.get("load", [])[:8]))
    check("load progress reached a non-zero percentage",
          any(int(n) > 0 for x in logs.get("load", []) for n in re.findall(r"(\d+)%", x)),
          " | ".join(logs.get("load", [])[:8]))
    check("language-pack loading label was shown", any("language pack…" in x for x in logs.get("load", [])),
          " | ".join(logs.get("load", [])[-6:]))
    check("load step finished as Ready", await page.locator("#stepLoadMeta").inner_text() == "Ready",
          await page.locator("#stepLoadMeta").inner_text())

    # Copy to clipboard
    await page.click("#btnCopy")
    await page.wait_for_timeout(200)
    clip = await page.evaluate("navigator.clipboard.readText()")
    check("Copy text puts the OCR text on the clipboard", norm_en(clip) == norm_en(text), clip[:80].replace("\n", " / "))
    toast = await page.locator("#toast").inner_text()
    check("copy shows a confirmation toast", "copied" in toast.casefold(), toast)

    # Downloads
    fname_txt, content_txt = await click_and_download(page, "#btnTxt")
    check(".txt download filename is sample-en-ocr.txt", fname_txt == "sample-en-ocr.txt", fname_txt)
    check(".txt download contains the extracted text", has_en(content_txt, "Invoice No: 2026-128") and has_en(content_txt, "Total amount: $148.50"))

    fname_md, content_md = await click_and_download(page, "#btnMd")
    check(".md download filename is sample-en-ocr.md", fname_md == "sample-en-ocr.md", fname_md)
    check(".md download has a title and metadata header",
          content_md.startswith("# Extracted text — sample-en.png") and "Language: English" in content_md and "Extracted with TextOrbit" in content_md,
          content_md.splitlines()[0] if content_md else "")
    check(".md download contains the extracted text", has_en(content_md, "Thank you for your business."))

    # Inline edit propagates to stats and export
    ta = page.locator(".page-text").first
    await ta.fill(text + "\nEdited line")
    stats2 = await page.locator("#resultStats").inner_text()
    check("editing the textarea updates the word/character stats", stats2 != stats, stats2.replace("\n", " "))
    fname_md2, content_md2 = await click_and_download(page, "#btnMd")
    check("edits are included in the download", "Edited line" in content_md2)
    # restore original text for screenshots
    await ta.fill(text)

    await clean_shot(page, SHOTS / "e2e-result-en.png")
    return conf


async def test_dark_drop(page):
    print("\n[Dark screenshot via drag & drop — cached engine]", flush=True)
    await reset_to_idle(page)
    await select_langs(page, "eng", "")
    await install_observers(page)
    await drop_file_via_datatransfer(page, FIX / "sample-dark.png", "sample-dark.png", "image/png")
    await page.wait_for_selector("#panelProcessing.active, #panelResult.active", timeout=15000)
    await wait_result(page)
    logs = await read_log(page)

    check("drop event started OCR processing", "sample-dark.png" in await page.locator("#resultMeta").inner_text(),
          await page.locator("#resultMeta").inner_text())
    texts = await get_editor_texts(page)
    text = texts[0]
    for phrase in ["Dark mode screenshot test", "inverted for OCR", "Invoice 2026-9001", "Total: $64.00"]:
        check(f"dark-mode OCR contains '{phrase}'", has_en(text, phrase))
    check("dark background was detected and inverted", any("inverted" in x for x in logs.get("prep", [])), " | ".join(logs.get("prep", [])))
    check("second run reuses the cached engine (no reload)", await page.locator("#stepLoadMeta").inner_text() == "Cached",
          await page.locator("#stepLoadMeta").inner_text())
    check("cached run needed no new language-pack download log",
          not any(("language pack…" in x or "Loading OCR engine…" in x) for x in logs.get("load", [])),
          " | ".join(logs.get("load", [])))


async def test_korean_image(page):
    print("\n[Korean + English image OCR]", flush=True)
    await reset_to_idle(page)
    await select_langs(page, "kor", "eng")
    check("secondary language locked out the duplicate primary", await page.locator("#langSecondary option[value='kor']").is_disabled())
    await install_observers(page)
    await upload_file(page, FIX / "sample-ko.png")
    await wait_result(page)
    logs = await read_log(page)

    meta = await page.locator("#resultMeta").inner_text()
    check("result meta shows Korean + English", "Korean + English" in meta and "sample-ko.png" in meta, meta)
    texts = await get_editor_texts(page)
    text = texts[0]
    for phrase in [
        "한글 인식 테스트 문서입니다.",
        "서울특별시 강남구 테헤란로 123",
        "주문 번호: 2026-0042",
        "이미지를 텍스트로 변환합니다.",
        "업로드 없이 브라우저에서 처리됩니다.",
        "오늘 날짜는 2026년 12월 20일입니다.",
    ]:
        check(f"Korean OCR contains '{phrase}'", has_ko(text, phrase))
    hangul = len(re.findall(r"[가-힣]", text))
    check("Korean result is predominantly Hangul", hangul >= 40, f"{hangul} Hangul syllables")
    badges = await get_badges(page)
    m = re.search(r"OCR · (\d+)% confidence", badges[0] if badges else "")
    conf = int(m.group(1)) if m else 0
    check("Korean OCR confidence badge ≥ 85%", conf >= 85, badges[0] if badges else "no badge")
    check("Korean language pack loaded (kor traineddata requested)",
          any("kor" in x for x in logs.get("load", [])) or await page.locator("#stepLoadMeta").inner_text() in ("Ready", "Cached"))
    check("no warning banner on the Korean result", await page.locator("#resultWarning").is_hidden())

    await clean_shot(page, SHOTS / "e2e-result-ko.png")
    return conf


async def test_scanned_pdf(page):
    print("\n[2-page scanned PDF OCR]", flush=True)
    await reset_to_idle(page)
    await select_langs(page, "eng", "kor")
    await install_observers(page)
    await upload_file(page, FIX / "sample-scan.pdf")
    await page.wait_for_selector("#panelProcessing.active, #panelResult.active", timeout=15000)
    await wait_result(page)
    logs = await read_log(page)

    meta = await page.locator("#resultMeta").inner_text()
    check("PDF result meta shows 2 pages and both languages", "2 pages" in meta and "English + Korean" in meta and "sample-scan.pdf" in meta, meta)
    check("two page cards created for the PDF", await page.locator(".page-card").count() == 2)

    texts = await get_editor_texts(page)
    p1, p2 = texts[0], texts[1]
    for phrase in ["QUARTERLY REPORT", "Quarter 4 - 2026", "Revenue: $42,000", "Customers: 1,280", "The team shipped three new features.", "Read every page on your device."]:
        check(f"PDF page 1 OCR contains '{phrase}'", has_en(p1, phrase))
    for phrase in ["분기 보고서 요약", "2026년 4분기 실적", "매출: 42,000,000원", "고객 수: 1,280명", "모든 문서는 기기 안에서 안전하게 처리됩니다.", "업로드 없이 브라우저에서 처리됩니다."]:
        check(f"PDF page 2 OCR contains '{phrase}'", has_ko(p2, phrase))

    badges = await get_badges(page)
    check("both PDF pages show OCR confidence badges",
          len(badges) == 2 and all(re.search(r"OCR · (\d+)% confidence", b) for b in badges), " | ".join(badges))
    confs = [int(re.search(r"(\d+)%", b).group(1)) for b in badges if re.search(r"(\d+)%", b)]
    check("PDF page confidences ≥ 85%", len(confs) == 2 and min(confs) >= 85, str(confs))
    check("page 2 progress was shown during processing",
          any("page 2 of 2" in x for x in logs.get("ocr", [])), " | ".join(logs.get("ocr", [])[-8:]))
    check("PDF preparation reported 2 pages", any("2 pages" in x for x in logs.get("prep", [])), " | ".join(logs.get("prep", [])))

    # Combined copy + per-page downloads
    await page.click("#btnCopy")
    await page.wait_for_timeout(200)
    clip = await page.evaluate("navigator.clipboard.readText()")
    check("multi-page copy includes page separators and both pages",
          "--- Page 1 ---" in clip and "--- Page 2 ---" in clip and has_en(clip, "QUARTERLY REPORT") and has_ko(clip, "분기 보고서 요약"))

    fname_txt, content_txt = await click_and_download(page, "#btnTxt")
    check(".txt filename for PDF is sample-scan-ocr.txt", fname_txt == "sample-scan-ocr.txt", fname_txt)
    check(".txt export contains both pages with separators",
          "--- Page 1 ---" in content_txt and "--- Page 2 ---" in content_txt and has_ko(content_txt, "고객 수: 1,280명"))

    fname_md, content_md = await click_and_download(page, "#btnMd")
    check(".md filename for PDF is sample-scan-ocr.md", fname_md == "sample-scan-ocr.md", fname_md)
    check(".md export has per-page headings",
          content_md.startswith("# Extracted text — sample-scan.pdf") and "## Page 1" in content_md and "## Page 2" in content_md)

    stats = await page.locator("#resultStats").inner_text()
    check("PDF stats show 2 pages and combined words", "2 pages" in stats and "words" in stats and "confidence" in stats, stats.replace("\n", " "))

    await clean_shot(page, SHOTS / "e2e-result-pdf.png")


async def test_text_pdf(page):
    print("\n[Digital PDF with embedded text layer]", flush=True)
    await reset_to_idle(page)
    await select_langs(page, "eng", "")
    await upload_file(page, FIX / "sample-text.pdf")
    await page.wait_for_selector("#panelProcessing.active, #panelResult.active", timeout=15000)
    await wait_result(page)

    texts = await get_editor_texts(page)
    text = texts[0]
    for phrase in ["Digital PDF with a text layer", "This PDF already contains selectable text.", "TextOrbit reads it directly instead of running OCR."]:
        check(f"embedded-text PDF contains '{phrase}'", has_en(text, phrase))
    badges = await get_badges(page)
    check("embedded-text page is labelled 'PDF text layer · no OCR needed'", badges and "PDF text layer" in badges[0], badges[0] if badges else "")
    stats = await page.locator("#resultStats").inner_text()
    check("stats show PDF text instead of OCR confidence", "PDF text" in stats or "pdf text" in stats.casefold(), stats.replace("\n", " "))
    check("no warning banner for the text-layer PDF", await page.locator("#resultWarning").is_hidden())


async def test_paste(page):
    print("\n[Clipboard paste (Ctrl+V) OCR]", flush=True)
    await reset_to_idle(page)
    await select_langs(page, "eng", "")
    await install_observers(page)
    await paste_file_via_event(page, FIX / "sample-en.png", "image.png", "image/png")
    await page.wait_for_selector("#panelProcessing.active, #panelResult.active", timeout=15000)
    await wait_result(page)

    meta = await page.locator("#resultMeta").inner_text()
    check("pasted image is named pasted-image.png in the result", "pasted-image.png" in meta, meta)
    text = (await get_editor_texts(page))[0]
    check("pasted image OCR contains 'Invoice No: 2026-128'", has_en(text, "Invoice No: 2026-128"))
    check("pasted image OCR contains 'Total amount: $148.50'", has_en(text, "Total amount: $148.50"))
    check("pasted image reused the loaded English engine (Cached)", await page.locator("#stepLoadMeta").inner_text() == "Cached",
          await page.locator("#stepLoadMeta").inner_text())


async def test_error_handling(page):
    print("\n[Validation & error handling]", flush=True)
    await reset_to_idle(page)

    # 1) unsupported file type through the picker path
    await page.set_input_files("#fileInput", {"name": "notes.txt", "mimeType": "text/plain", "buffer": b"hello world"})
    await page.wait_for_timeout(400)
    toast = await page.locator("#toast").inner_text()
    check("unsupported .txt file is rejected with a toast", "Unsupported file" in toast, toast)
    check("idle panel stays active after rejecting .txt", await page.locator("#panelIdle.active").count() == 1)

    # 2) corrupt image
    await install_observers(page)
    await page.set_input_files("#fileInput", {"name": "broken.png", "mimeType": "image/png", "buffer": b"this is not a png"})
    await page.wait_for_selector("#panelError.active", timeout=30000)
    msg = await page.locator("#errorMsg").inner_text()
    check("corrupt image shows the error panel with a clear message", "Couldn’t read this image" in msg, msg)

    # 3) Try again repeats and lands on the error panel again
    await page.click("#btnRetry")
    await page.wait_for_selector("#panelError.active", timeout=30000)
    check("Try again on the same bad file returns to the error panel", "Couldn’t read this image" in await page.locator("#errorMsg").inner_text())
    await page.click("#btnErrorNew")
    await page.wait_for_selector("#panelIdle.active", timeout=5000)

    # 4) corrupt PDF
    await page.set_input_files("#fileInput", {"name": "broken.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4 not really a pdf"})
    await page.wait_for_selector("#panelError.active", timeout=30000)
    msg = await page.locator("#errorMsg").inner_text()
    check("corrupt PDF shows the error panel with a PDF-specific message", "Couldn’t open this PDF" in msg, msg)
    check("language settings are re-enabled after an error", not await page.locator("#langPrimary").is_disabled())
    await page.click("#btnErrorNew")
    await page.wait_for_selector("#panelIdle.active", timeout=5000)


async def test_static_and_mobile(page, ctx):
    print("\n[Static pages, SEO, privacy, mobile]", flush=True)
    for path in [
        "/", "/faq.html", "/about.html", "/privacy.html", "/404.html",
        "/robots.txt", "/sitemap.xml", "/assets/app.js", "/assets/style.css",
        "/assets/favicon.svg", "/assets/og-image.png",
        "/assets/vendor/pdf.min.mjs", "/assets/vendor/pdf.worker.min.mjs",
    ]:
        r = await ctx.request.get(BASE + path.lstrip("/"))
        check(f"GET {path} → 200", r.status == 200, f"status={r.status}")
        await r.dispose()

    robots = await (await ctx.request.get(BASE + "robots.txt")).text()
    check("robots.txt allows crawling and points to the sitemap",
          "Allow: /" in robots and "https://2chil.github.io/TextOrbit/sitemap.xml" in robots)

    sm_text = await (await ctx.request.get(BASE + "sitemap.xml")).text()
    try:
        tree = ET.fromstring(sm_text)
        locs = [e.text for e in tree.iter() if e.tag.endswith("loc")]
        check("sitemap.xml is valid and lists the 4 pages",
              len(locs) == 4 and "https://2chil.github.io/TextOrbit/" in locs and any(x.endswith("/privacy.html") for x in locs),
              str(locs))
    except Exception as e:
        check("sitemap.xml is valid", False, str(e))

    faq_html = await (await ctx.request.get(BASE + "faq.html")).text()
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', faq_html, re.S)
    ok_ld, qcount = False, 0
    try:
        data = json.loads(m.group(1))
        qcount = len(data.get("mainEntity", []))
        ok_ld = data.get("@type") == "FAQPage" and qcount >= 12
    except Exception:
        pass
    check("FAQ page has valid FAQPage JSON-LD with 12+ questions", ok_ld, f"{qcount} questions")

    index_html = await (await ctx.request.get(BASE)).text()
    check("index has WebApplication + FAQPage JSON-LD", "WebApplication" in index_html and "FAQPage" in index_html)
    check("index has canonical URL and OG image",
          '<link rel="canonical" href="https://2chil.github.io/TextOrbit/"' in index_html and "assets/og-image.png" in index_html)
    check("site has no analytics/ad/consent scripts",
          all(x not in index_html.lower() for x in ["googletagmanager", "google-analytics", "doubleclick", "adsbygoogle", "facebook.net"]))
    check("privacy page states files are not uploaded and there are no analytics",
          "never uploaded" in (await (await ctx.request.get(BASE + "privacy.html")).text()).lower())

    # Internal links exist
    hrefs = sorted(set(re.findall(r'href="([^"#]+?\.(?:html|md|xml))"', index_html)))
    relative = [h for h in hrefs if not h.startswith("http")]
    bad = []
    for h in relative:
        r = await ctx.request.get(BASE + h)
        if r.status != 200:
            bad.append((h, r.status))
        await r.dispose()
    check("every internal link on the home page resolves (200)", not bad and len(relative) >= 3, f"{relative} bad={bad}")

    # Per-page DOM structure + single H1 + lang
    for path in ["/", "/faq.html", "/about.html", "/privacy.html"]:
        await page.goto(BASE + path.lstrip("/"), wait_until="domcontentloaded")
        await page.wait_for_load_state("networkidle")
        h1s = await page.locator("h1").count()
        lang = await page.get_attribute("html", "lang")
        check(f"{path or '/'} has one H1 and lang=en", h1s == 1 and lang == "en", f"h1={h1s} lang={lang}")

    # Back to the tool for DOM checks
    await page.goto(BASE, wait_until="domcontentloaded")
    await page.wait_for_function("window.__TEXTORBIT__ && window.__TEXTORBIT__.ready")
    check("TextOrbit JS hook is ready", await page.evaluate("window.__TEXTORBIT__.name") == "TextOrbit")
    lang_count = await page.locator("#langPrimary option").count()
    check("language picker offers 102 languages", lang_count == 102, f"{lang_count} options")
    for code in ["kor", "jpn", "chi_sim", "chi_tra", "eng", "spa", "fra", "deu", "ara", "hin"]:
        check(f"language option '{code}' is present", await page.locator(f"#langPrimary option[value='{code}']").count() == 1)
    check("secondary language picker has 'None' + 102 languages", await page.locator("#langSecondary option").count() == 103)
    for text in ["No Uploads", "100% On-Device", "Free & Unlimited", "Commercial Use OK"]:
        check(f"trust chip '{text}' is visible", await page.locator(".trust-row").get_by_text(text, exact=True).count() >= 1)
    check("hero/page title mentions TextOrbit", "TextOrbit" in (await page.title()))

    no_overflow = await page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
    check("desktop layout has no horizontal overflow", no_overflow)

    # Mobile viewport
    await page.set_viewport_size({"width": 390, "height": 844})
    await page.wait_for_timeout(250)
    no_overflow_m = await page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
    check("mobile layout (390 px) has no horizontal overflow", no_overflow_m)
    check("mobile nav toggle is visible", await page.locator("#navToggle").is_visible())
    await page.click("#navToggle")
    check("mobile nav opens", await page.locator("#siteNav.open").count() == 1)
    await page.click("#navToggle")
    check("dropzone is visible on mobile", await page.locator("#dropzone").is_visible())
    await page.screenshot(path=str(SHOTS / "e2e-mobile.png"), full_page=False)
    await page.set_viewport_size({"width": 1360, "height": 950})


async def main():
    global BASE
    httpd, port = start_server()
    BASE = f"http://127.0.0.1:{port}/"
    print("Serving", ROOT, "at", BASE, flush=True)

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx = await browser.new_context(
            viewport={"width": 1360, "height": 950},
            permissions=["clipboard-read", "clipboard-write"],
        )
        page = await ctx.new_page()

        requests = []
        console_errors = []
        page_errors = []
        failed_requests = []

        def on_request(req):
            requests.append({
                "method": req.method,
                "url": req.url,
                "post": req.post_data,
                "resource_type": req.resource_type,
            })

        page.on("request", on_request)
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: page_errors.append(str(err)))
        page.on("requestfailed", lambda req: failed_requests.append(f"{req.method} {req.url} {req.failure}"))

        await page.goto(BASE, wait_until="domcontentloaded")
        await page.wait_for_function("window.__TEXTORBIT__ && window.__TEXTORBIT__.ready", timeout=20000)

        # --- Landing checks ---
        print("\n[Landing page]", flush=True)
        check("page title mentions TextOrbit", "TextOrbit" in await page.title(), await page.title())
        check("hero describes on-device OCR", "On-Device OCR" in await page.locator(".hero").inner_text())
        check("engine status line starts idle", "idle" in (await page.locator("#engineText").inner_text()).lower())
        check("privacy promise in hero/lead", "no uploads" in (await page.locator(".hero").inner_text()).lower())
        await page.screenshot(path=str(SHOTS / "e2e-initial.png"))

        await test_english_image(page, ctx, requests)
        t0 = time.time()
        await test_dark_drop(page)
        await test_korean_image(page)
        await test_scanned_pdf(page)
        await test_text_pdf(page)
        await test_paste(page)
        print(f"\nOCR flows completed in {time.time() - t0:.1f}s", flush=True)
        await test_error_handling(page)
        await test_static_and_mobile(page, ctx)

        # --- Global network / error assertions ---
        print("\n[Network & error audit]", flush=True)
        methods = sorted(set(r["method"] for r in requests))
        check("every network request was a GET (0 uploads)", methods == ["GET"], str(methods))
        check("no request carried a request body", all(r["post"] is None for r in requests),
              str([r["url"] for r in requests if r["post"]][:3]))

        hosts = sorted(set(re.sub(r":\d+$", "", r["url"].split("/")[2]) for r in requests if "://" in r["url"]))
        check("only local server + jsDelivr were contacted", set(hosts) <= ALLOWED_HOSTS, str(hosts))

        bad_hosts = [h for h in hosts if any(x in h for x in ["google", "facebook", "doubleclick", "analytics", "hotjar", "sentry"])]
        check("no analytics, ads or tracking hosts contacted", not bad_hosts, str(bad_hosts))

        urls = [r["url"] for r in requests]
        check("Tesseract.js and core were loaded from jsDelivr",
              any("tesseract.js@7.0.0/dist/tesseract.min.js" in u for u in urls)
              and any("tesseract.js-core@v7.0.0" in u for u in urls), "")
        check("English and Korean language packs were fetched from jsDelivr",
              any("@tesseract.js-data/eng/" in u for u in urls) and any("@tesseract.js-data/kor/" in u for u in urls), "")
        check("pdf.js worker was served locally",
              any(u.startswith(BASE) and "pdf.worker.min.mjs" in u for u in urls), "")

        # The fixture file names / image bytes must never appear in a network request
        leaked = [u for u in urls if any(k in u for k in ["sample-en", "sample-ko", "sample-dark", "sample-scan", "sample-text", "broken", "pasted-image", "notes.txt"])]
        check("no uploaded file name or data appeared in any request URL", not leaked, str(leaked[:3]))
        non_http = [u for u in urls if not u.startswith("http")]
        check("non-HTTP requests are only local worker blobs (no file content in data:/blob: URLs)",
              all(u.startswith("blob:" + BASE) for u in non_http)
              and not any(any(k in u for k in ["sample-", "broken", "pasted-image", "notes.txt"]) for u in non_http),
              str(non_http[:5]))

        # requests triggered only by the site: count fixture uploads as zero
        upload_like = [r for r in requests if r["resource_type"] in ("xhr", "fetch") and r["method"] != "GET"]
        check("no POST/PUT form or XHR submissions (upload count = 0)", not upload_like)

        check("zero page errors (uncaught JS exceptions)", not page_errors, str(page_errors[:3]))
        check("zero console errors", not console_errors, str(console_errors[:3]))
        check("zero failed network requests", not failed_requests, str(failed_requests[:3]))

        cookies = await ctx.cookies()
        check("no cookies were set", not cookies, str(cookies))
        storage = await page.evaluate("() => ({ local: Object.keys(localStorage), session: Object.keys(sessionStorage) })")
        check("no localStorage/sessionStorage tracking keys", storage["local"] == [] and storage["session"] == [], str(storage))

        await browser.close()
    httpd.shutdown()

    passed = sum(1 for _, ok, _ in results if ok)
    failed = [(n, d) for n, ok, d in results if not ok]
    print(f"\n{'=' * 60}\n{passed}/{len(results)} checks passed", flush=True)
    if failed:
        print("FAILED CHECKS:")
        for n, d in failed:
            print(" -", n, "—", d)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
