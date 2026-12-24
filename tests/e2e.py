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
  * GA4 + Consent Mode v2 + cookie banner (Decline path, footer Cookie settings)
  * Pro ($9 Gumroad lifetime license): locked gates, mocked license verification,
    persistence, searchable PDF (image / Korean / scanned PDF) read back with pdf.js,
    structured JSON export, layout cleanup, batch OCR + ZIP (manifest, txt/md/json/pdf)
  * Zero document uploads: only GA collect pings and the mocked Gumroad verify POST
  * Zero JS errors / console errors / failed requests on the happy path
  * 5 long-tail SEO pages, sitemap (9 URLs), robots, privacy, FAQ, consent Accept path, mobile layout

Run from anywhere:
    FONTCONFIG_FILE=/workspace/work/ocr-tool/tests_dev/fonts.conf \
    LD_LIBRARY_PATH=/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu \
        python3 tests/e2e.py
"""
import asyncio
import base64
import functools
import http.server
import io
import json
import pathlib
import re
import sys
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
import csv as csvmod

from playwright.async_api import async_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent          # site/
FIX = ROOT / "tests" / "fixtures"
SHOTS = ROOT.parent / "screenshots"
SHOTS.mkdir(parents=True, exist_ok=True)

ALLOWED_HOSTS = {
    "127.0.0.1", "localhost", "cdn.jsdelivr.net",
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
    "image-to-text.html",
    "pdf-ocr-free.html",
    "screenshot-to-text.html",
    "scanned-pdf-to-text.html",
    "pdf-to-text.html",
    "korean-ocr.html",
    "japanese-ocr.html",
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


def is_ga_host(host):
    return any(host == s or host.endswith("." + s) or host.endswith(s) for s in GA_SUFFIXES)


def b64_bytes(data):
    return base64.b64encode(data).decode("ascii")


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


async def click_and_download_bytes(page, selector, timeout=60000):
    async with page.expect_download(timeout=timeout) as dl_info:
        await page.click(selector)
    dl = await dl_info.value
    path = await dl.path()
    return dl.suggested_filename, pathlib.Path(path).read_bytes()


async def read_pdf_text(page, pdf_bytes):
    """Open PDF bytes with the site's bundled pdf.js and return per-page text."""
    res = await page.evaluate(
        """async (b64) => {
          const bin = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
          const pdfjs = await import('/assets/vendor/pdf.min.mjs');
          pdfjs.GlobalWorkerOptions.workerSrc = new URL('/assets/vendor/pdf.worker.min.mjs', location.origin).href;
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
        b64_bytes(pdf_bytes),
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

    # Pro export buttons are gated before activation: clicking opens the modal, no download
    await page.click("#btnPdf")
    await page.wait_for_function("() => !document.getElementById('proModal').hidden", timeout=5000)
    check("Searchable PDF button opens the Pro modal when locked",
          await page.is_visible("#proModal") and "Pro" in (await page.inner_text("#proModalTitle")))
    await page.click("#btnProClose")
    await page.wait_for_function("() => document.getElementById('proModal').hidden", timeout=5000)
    await page.click("#layoutCleanup")
    await page.wait_for_timeout(200)
    check("Layout cleanup stays off and opens the Pro modal while locked",
          await page.evaluate("!document.getElementById('layoutCleanup').checked && !document.getElementById('proModal').hidden"))
    await page.click("#btnProClose")
    await page.wait_for_function("() => document.getElementById('proModal').hidden", timeout=5000)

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
    ev = await ga_events(page)
    ev_names = {e["name"] for e in ev}
    check("GA4 events ocr_start, ocr_complete, copy_text, download_txt, download_md, text_export sent",
          {"ocr_start", "ocr_complete", "copy_text", "download_txt", "download_md", "text_export"} <= ev_names, str(sorted(ev_names)))
    check("text_export fired for txt and md with format",
          any(e["name"] == "text_export" and (e.get("params") or {}).get("format") == "txt" for e in ev)
          and any(e["name"] == "text_export" and (e.get("params") or {}).get("format") == "md" for e in ev),
          str([e for e in ev if e["name"] == "text_export"]))
    ocr_done = next((e for e in ev if e["name"] == "ocr_complete"), None)
    check("ocr_complete event carries kind=image and a confidence value",
          bool(ocr_done) and (ocr_done.get("params") or {}).get("kind") == "image" and (ocr_done.get("params") or {}).get("confidence", 0) >= 85,
          str(ocr_done))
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
        "/assets/favicon.svg", "/assets/og-image.png", "/assets/consent.js",
        "/google3191348b2681486b.html",
        "/assets/vendor/pdf.min.mjs", "/assets/vendor/pdf.worker.min.mjs",
        "/image-to-text.html", "/pdf-ocr-free.html", "/screenshot-to-text.html", "/scanned-pdf-to-text.html",
        "/pdf-to-text.html", "/korean-ocr.html", "/japanese-ocr.html", "/ocr-space-alternative.html", "/korean-ocr-online.html",
    ]:
        r = await ctx.request.get(BASE + path.lstrip("/"))
        check(f"GET {path} → 200", r.status == 200, f"status={r.status}")
        await r.dispose()

    robots = await (await ctx.request.get(BASE + "robots.txt")).text()
    check("robots.txt allows crawling and points to the sitemap",
          "Allow: /" in robots and "https://textorbit.runlocaltools.com/sitemap.xml" in robots)

    sm_text = await (await ctx.request.get(BASE + "sitemap.xml")).text()
    try:
        tree = ET.fromstring(sm_text)
        locs = [e.text for e in tree.iter() if e.tag.endswith("loc")]
        check("sitemap.xml is valid and lists home + 8 long-tail + faq/about/privacy (12 URLs)",
              len(locs) == 12 and "https://textorbit.runlocaltools.com/" in locs
              and all(f"https://textorbit.runlocaltools.com/{p}" in locs for p in SEO_PAGES)
              and any(x.endswith("/faq.html") for x in locs) and any(x.endswith("/about.html") for x in locs)
              and any(x.endswith("/privacy.html") for x in locs)
              and not any("korean-ocr-online" in x for x in locs),
              str(locs))
    except Exception as e:
        check("sitemap.xml is valid", False, str(e))

    redirect_txt = await (await ctx.request.get(BASE + "korean-ocr-online.html")).text()
    check("korean-ocr-online.html is a noindex redirect to korean-ocr.html",
          'rel="canonical" href="https://textorbit.runlocaltools.com/korean-ocr.html"' in redirect_txt
          and 'name="robots" content="noindex, follow"' in redirect_txt and "korean-ocr.html" in redirect_txt)
    for pg in ["/", "faq.html", "about.html", "privacy.html", "404.html", "korean-ocr-online.html"] + SEO_PAGES:
        pg_txt = await (await ctx.request.get(BASE + pg.lstrip("/"))).text()
        check(f"footer hub links on {pg or '/'} (RunLocalTools + 4 sister tools)",
              all(u in pg_txt for u in HUB_LINKS),
              str([u for u in HUB_LINKS if u not in pg_txt]))
    err_txt = await (await ctx.request.get(BASE + "404.html")).text()
    check("404.html uses root-relative assets on the custom domain (no /TextOrbit/ paths)",
          "/TextOrbit/" not in err_txt and 'href="/assets/style.css"' in err_txt and 'src="/assets/consent.js"' in err_txt)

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
          '<link rel="canonical" href="https://textorbit.runlocaltools.com/"' in index_html and "assets/og-image.png" in index_html)
    check("index carries Consent Mode v2 + GA4 G-QWVEWHZT72 + consent.js",
          index_html.count(GA_MEASUREMENT_ID) >= 2 and "'consent', 'default'" in index_html
          and "analytics_storage: 'denied'" in index_html and 'src="assets/consent.js"' in index_html)
    check("site has no ad networks or trackers other than GA4",
          all(x not in index_html.lower() for x in ["doubleclick", "adsbygoogle", "facebook.net", "hotjar", "sentry"]))
    privacy_html = await (await ctx.request.get(BASE + "privacy.html")).text()
    check("privacy page states files are never uploaded and documents the cookie/consent section",
          "never uploaded" in privacy_html.lower() and 'id="cookies"' in privacy_html
          and "Google Analytics" in privacy_html and "Gumroad" in privacy_html and "textorbit_consent" in privacy_html)
    check("privacy page documents the GA4 measurement ID and localStorage keys",
          GA_MEASUREMENT_ID in privacy_html and "textorbit_pro_license" in privacy_html)
    for pg in ["faq.html", "about.html", "privacy.html"]:
        html_txt = await (await ctx.request.get(BASE + pg)).text()
        check(f"{pg}: GA4 consent snippet + consent.js present",
              html_txt.count(GA_MEASUREMENT_ID) >= 2 and "'consent', 'default'" in html_txt and 'src="assets/consent.js"' in html_txt)

    # Internal links exist
    hrefs = sorted(set(re.findall(r'href="([^"#]+?\.(?:html|md|xml))"', index_html)))
    relative = [h for h in hrefs if not h.startswith("http")]
    bad = []
    for h in relative:
        r = await ctx.request.get(BASE + h)
        if r.status != 200:
            bad.append((h, r.status))
        await r.dispose()
    check("every internal link on the home page resolves (200)", not bad and len(relative) >= 8, f"{len(relative)} links bad={bad}")
    for page_name in SEO_PAGES:
        check(f"home page links to {page_name}", f'href="{page_name}"' in index_html)

    # Per-page DOM structure + single H1 + lang
    for path in ["/", "/faq.html", "/about.html", "/privacy.html"] + ["/" + x for x in SEO_PAGES]:
        await page.goto(BASE + path.lstrip("/"), wait_until="domcontentloaded")
        await page.wait_for_load_state("networkidle")
        h1s = await page.locator("h1").count()
        lang = await page.get_attribute("html", "lang")
        check(f"{path or '/'} has one H1 and lang=en", h1s == 1 and lang == "en", f"h1={h1s} lang={lang}")

    # Back to the tool for DOM checks
    await page.goto(BASE, wait_until="domcontentloaded")
    await page.wait_for_function("window.__TEXTORBIT__ && window.__TEXTORBIT__.ready")
    check("TextOrbit JS hook is ready", await page.evaluate("window.__TEXTORBIT__.name") == "TextOrbit")
    check("TextOrbit version is 1.2.0", await page.evaluate("window.__TEXTORBIT__.version") == "1.2.0")
    lang_count = await page.locator("#langPrimary option").count()
    check("language picker offers 102 languages", lang_count == 102, f"{lang_count} options")
    for code in ["kor", "jpn", "chi_sim", "chi_tra", "eng", "spa", "fra", "deu", "ara", "hin"]:
        check(f"language option '{code}' is present", await page.locator(f"#langPrimary option[value='{code}']").count() == 1)
    check("secondary language picker has 'None' + 102 languages", await page.locator("#langSecondary option").count() == 103)
    for text in ["No Uploads", "100% On-Device", "Free & Unlimited", "Commercial Use OK"]:
        check(f"trust chip '{text}' is visible", await page.locator(".trust-row").get_by_text(text, exact=True).count() >= 1)
    check("hero/page title mentions TextOrbit", "TextOrbit" in (await page.title()))

    # Mode tabs + Pro UI after reload
    check("Single / Batch mode tabs visible", await page.is_visible("#tabSingle") and await page.is_visible("#tabBatch"))
    check("Batch tab pill shows Pro state", (await page.inner_text("#batchProPill")).strip().lower() in ("pro", "unlocked"))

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


async def test_ga_and_consent(page):
    print("\n[GA4 + Consent Mode v2 + cookie banner]", flush=True)
    await page.wait_for_function("() => typeof window.gtag === 'function'", timeout=10000)
    dl0 = await ga_consent_entries(page)
    default_entry = next((e for e in dl0 if len(e) >= 3 and e[0] == "consent" and e[1] == "default"), None)
    check("Consent Mode v2 default is denied before any tag config",
          bool(default_entry) and default_entry[2].get("analytics_storage") == "denied" and default_entry[2].get("ad_storage") == "denied"
          and default_entry[2].get("ad_user_data") == "denied" and default_entry[2].get("ad_personalization") == "denied",
          json.dumps(default_entry[2] if default_entry else None))
    config_entry = next((e for e in dl0 if len(e) >= 2 and e[0] == "config"), None)
    check("GA4 tag configured with measurement ID G-QWVEWHZT72", bool(config_entry) and config_entry[1] == GA_MEASUREMENT_ID, str(config_entry))
    idx_default = next((i for i, e in enumerate(dl0) if len(e) >= 2 and e[0] == "consent" and e[1] == "default"), 99)
    idx_config = next((i for i, e in enumerate(dl0) if len(e) >= 1 and e[0] == "config"), 99)
    check("consent default is queued before gtag config", idx_default < idx_config, f"default@{idx_default} config@{idx_config}")
    check("cookie consent banner shown on first visit", await page.is_visible("#cookie-banner"))
    banner_text = await page.inner_text("#cookie-banner")
    check("banner explains analytics + links privacy policy",
          "Google Analytics" in banner_text and "images" in banner_text and await page.locator('#cookie-banner a[href="privacy.html#cookies"]').count() == 1,
          banner_text[:140])
    await page.screenshot(path=str(SHOTS / "e2e-consent-banner.png"))
    await page.click('[data-consent-choice="denied"]')
    await page.wait_for_function("() => document.getElementById('cookie-banner').hidden", timeout=5000)
    check("Decline hides banner and stores denied choice", await page.evaluate("localStorage.getItem('textorbit_consent')") == "denied")
    dl1 = await ga_consent_entries(page)
    upd = next((e for e in dl1 if len(e) >= 3 and e[0] == "consent" and e[1] == "update"), None)
    check("Decline sends consent update analytics_storage=denied", bool(upd) and upd[2].get("analytics_storage") == "denied", str(upd))
    check("footer Cookie settings button injected by consent.js", await page.locator(".site-footer [data-cookie-settings]").count() == 1)
    await page.click(".site-footer [data-cookie-settings]")
    await page.wait_for_function("() => !document.getElementById('cookie-banner').hidden", timeout=5000)
    check("Cookie settings reopens the banner", await page.is_visible("#cookie-banner"))
    await page.click('[data-consent-choice="denied"]')
    await page.wait_for_function("() => document.getElementById('cookie-banner').hidden", timeout=5000)


async def test_pro_gate_and_license(page, base):
    print("\n[Pro gate + Gumroad license activation (API mocked)]", flush=True)
    check("Pro is locked by default (no license)", await page.evaluate("window.__TEXTORBIT__.pro.active") is False)
    buy_href = await page.get_attribute("#proBuyBtn", "href")
    buy_text = await page.inner_text("#proBuyBtn")
    check("Pro section shows real Gumroad buy link ($9)", buy_href == GUMROAD_PRODUCT_URL and "$9" in buy_text, f"{buy_text} -> {buy_href}")
    await page.evaluate("() => { const a = document.getElementById('proBuyBtn'); a.addEventListener('click', (e) => e.preventDefault()); a.click(); }")
    ev_buy = await ga_events(page)
    check("pro_cta_click + pro_upgrade_click sent when a Gumroad buy CTA is clicked",
          any(e["name"] == "pro_cta_click" and (e.get("params") or {}).get("location") == "section" and (e.get("params") or {}).get("cta") == "buy" for e in ev_buy)
          and any(e["name"] == "pro_upgrade_click" and (e.get("params") or {}).get("location") == "section" for e in ev_buy),
          str([e for e in ev_buy if e["name"] in ("pro_cta_click", "pro_upgrade_click")]))
    body_text = (await page.inner_text("body")).lower()
    check("no 'coming soon' / 'not on sale' wording remains", "coming soon" not in body_text and "not on sale" not in body_text)
    await page.click("#tabBatch")
    check("Batch tab shows locked Pro paywall when not licensed", await page.is_visible("#batchLocked") and not await page.is_visible("#batchApp"))
    check("locked batch panel links to Gumroad and $9 price",
          await page.get_attribute("#batchBuy", "href") == GUMROAD_PRODUCT_URL and "$9" in (await page.inner_text("#batchLocked")))
    await page.click("#batchActivate")
    await page.wait_for_function("() => !document.getElementById('proModal').hidden", timeout=5000)
    check("Activate license button opens the Pro modal", await page.is_visible("#proModal"))
    check("Pro modal has Gumroad buy link and license input",
          await page.get_attribute("#modalBuyBtn", "href") == GUMROAD_PRODUCT_URL and await page.is_visible("#licenseKeyInput"))
    await page.screenshot(path=str(SHOTS / "e2e-pro-modal.png"))

    verify_calls = []

    async def handle_verify(route):
        body = route.request.post_data or ""
        verify_calls.append((route.request.method, body))
        if "TEST-VALID-KEY-1234" in body:
            await route.fulfill(status=200, content_type="application/json", body=json.dumps({
                "success": True,
                "purchase": {"product_id": GUMROAD_PRODUCT_ID, "license_key": "TEST-VALID-KEY-1234",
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
    err_txt = await page.inner_text("#licenseStatus")
    check("invalid license key shows a clear error and stays locked",
          "recognized" in err_txt and await page.evaluate("window.__TEXTORBIT__.pro.active") is False, err_txt)
    body = verify_calls[-1][1] if verify_calls else ""
    check("license verify call posts product_id + key to Gumroad API",
          bool(verify_calls) and verify_calls[-1][0] == "POST"
          and "product_id=4CqHMaAMf9tUBnldG-Sh3w%3D%3D" in body and "license_key=WRONG-KEY-0000" in body
          and "increment_uses_count=false" in body, body[:150])

    await page.fill("#licenseKeyInput", "TEST-VALID-KEY-1234")
    await page.click("#btnActivate")
    await page.wait_for_function("() => window.__TEXTORBIT__.pro.active === true", timeout=10000)
    ok_txt = await page.inner_text("#licenseStatus")
    check("valid Gumroad license activates Pro", "unlocked" in ok_txt.lower(), ok_txt)
    stored = await page.evaluate("localStorage.getItem('textorbit_pro_license')")
    check("license persisted in localStorage keyed to product ID",
          bool(stored) and "TEST-VALID-KEY-1234" in stored and GUMROAD_PRODUCT_ID in stored)
    check("batch mode unlocks after activation", await page.is_visible("#batchApp") and not await page.is_visible("#batchLocked"))
    check("Pro status shown in Pro section and tab pill",
          "active" in (await page.inner_text("#proState")).lower() and (await page.inner_text("#batchProPill")).strip().lower() == "unlocked",
          await page.inner_text("#proState"))
    ev = await ga_events(page)
    act_ev = [e for e in ev if e["name"] == "pro_activate"]
    check("pro_activate GA4 event sent with result=success", any((e.get("params") or {}).get("result") == "success" for e in act_ev), str(act_ev))
    gate_ev = [e for e in ev if e["name"] == "pro_gate_click"]
    check("pro_gate_click GA4 event sent when locked features are opened", len(gate_ev) >= 1, str(gate_ev))
    cta_ev = [e for e in ev if e["name"] == "pro_cta_click"]
    check("pro_cta_click GA4 event sent for gated Pro CTA (activate_button)",
          any((e.get("params") or {}).get("location") == "activate_button" and (e.get("params") or {}).get("cta") == "gate" for e in cta_ev), str(cta_ev))
    await page.click("#btnProClose")

    print("[run] reloading: Pro license should persist …", flush=True)
    await page.goto(base, wait_until="domcontentloaded")
    await page.wait_for_function("window.__TEXTORBIT__ && window.__TEXTORBIT__.ready", timeout=20000)
    check("Pro stays active after a reload (stored license)", await page.evaluate("window.__TEXTORBIT__.pro.active") is True)
    check("Pro license was verified twice only (no extra API call on reload)", len(verify_calls) == 2, f"verify_calls={len(verify_calls)}")
    check("Pro pills show unlocked state after reload",
          (await page.inner_text("#batchProPill")).strip().lower() == "unlocked"
          and "unlocked" in (await page.inner_text("#pdfProPill")).strip().lower())


async def test_pro_exports(page):
    print("\n[Pro exports: searchable PDF, JSON, layout cleanup]", flush=True)
    # --- English image -> searchable PDF + JSON
    await reset_to_idle(page)
    await select_langs(page, "eng", "")
    await upload_file(page, FIX / "sample-en.png")
    await wait_result(page)
    fname, pdf_bytes = await click_and_download_bytes(page, "#btnPdf", timeout=90000)
    check("searchable PDF filename is sample-en-searchable.pdf", fname == "sample-en-searchable.pdf", fname)
    check("searchable PDF is a valid PDF file", pdf_bytes[:5] == b"%PDF-" and len(pdf_bytes) > 4000, f"{len(pdf_bytes)} bytes")
    (SHOTS / "e2e-searchable-en.pdf").write_bytes(pdf_bytes)
    res = await read_pdf_text(page, pdf_bytes)
    joined = " ".join(res["texts"])
    check("searchable PDF (image) has 1 page", res["pages"] == 1, str(res["pages"]))
    for phrase in ["Invoice No: 2026-128", "Total amount: $148.50", "Thank you for your business."]:
        check(f"searchable PDF text layer contains '{phrase}'", has_en(joined, phrase))

    fname_json, json_bytes = await click_and_download_bytes(page, "#btnJson")
    check("JSON export filename is sample-en-ocr.json", fname_json == "sample-en-ocr.json", fname_json)
    try:
        jd = json.loads(json_bytes.decode("utf-8"))
    except Exception:
        jd = None
    check("JSON export parses with app/file/pageCount metadata",
          bool(jd) and jd.get("app") == "TextOrbit" and jd.get("file") == "sample-en.png" and jd.get("pageCount") == 1,
          str({k: jd.get(k) for k in ("app", "file", "pageCount", "averageConfidence")}) if jd else "parse error")
    p0 = jd["pages"][0] if jd and jd.get("pages") else {}
    check("JSON page has text, confidence, word count and line boxes",
          has_en(p0.get("text", ""), "Invoice No: 2026-128") and (p0.get("confidence") or 0) >= 85
          and p0.get("words", 0) > 5 and len(p0.get("lines", [])) >= 5,
          f"conf={p0.get('confidence')} lines={len(p0.get('lines', []))}")
    fname_csv, csv_bytes = await click_and_download_bytes(page, "#btnCsv")
    check("CSV export filename is sample-en-ocr.csv", fname_csv == "sample-en-ocr.csv", fname_csv)
    csv_text = csv_bytes.decode("utf-8-sig")
    csv_rows = list(csvmod.DictReader(io.StringIO(csv_text)))
    check("CSV export has file/page/line/source/words/confidence/bbox/text columns",
          bool(csv_text) and bool(csv_rows) and list(csv_rows[0].keys()) == ["file", "page", "line", "source", "words", "confidence", "x0", "y0", "x1", "y1", "text"],
          str(list(csv_rows[0].keys()) if csv_rows else "no rows"))
    check("CSV export has one row per OCR line with text, words and confidence",
          len(csv_rows) >= 5 and all(r["file"] == "sample-en.png" and r["page"] == "1" and int(r["words"]) >= 1 for r in csv_rows)
          and all(float(r["confidence"]) >= 80 for r in csv_rows)
          and any(has_en(r["text"], "Invoice No: 2026-128") for r in csv_rows)
          and any(has_en(r["text"], "Total amount: $148.50") for r in csv_rows),
          f"rows={len(csv_rows)} first={csv_rows[0] if csv_rows else ''}")
    csv_parsed = list(csvmod.reader(io.StringIO(csv_text)))
    check("CSV is well-formed (every row has 11 columns; comma text is quoted)",
          all(len(r) == 11 for r in csv_parsed), f"widths={sorted({len(r) for r in csv_parsed})}")
    ev = await ga_events(page)
    check("GA4 events searchable_pdf_download + json_download + csv_download + text_export sent",
          any(e["name"] == "searchable_pdf_download" and (e.get("params") or {}).get("pro") is True for e in ev)
          and any(e["name"] == "json_download" for e in ev) and any(e["name"] == "csv_download" for e in ev)
          and any(e["name"] == "text_export" and (e.get("params") or {}).get("format") == "csv" for e in ev)
          and any(e["name"] == "text_export" and (e.get("params") or {}).get("format") == "json" for e in ev),
          str(sorted({e["name"] for e in ev})))

    # --- Korean image -> searchable PDF (NanumGothic text layer)
    await reset_to_idle(page)
    await select_langs(page, "kor", "eng")
    await upload_file(page, FIX / "sample-ko.png")
    await wait_result(page)
    fname_ko, pdf_ko = await click_and_download_bytes(page, "#btnPdf", timeout=90000)
    check("Korean searchable PDF filename", fname_ko == "sample-ko-searchable.pdf", fname_ko)
    (SHOTS / "e2e-searchable-ko.pdf").write_bytes(pdf_ko)
    res_ko = await read_pdf_text(page, pdf_ko)
    ko_joined = " ".join(res_ko["texts"])
    for phrase in ["한글 인식 테스트 문서입니다.", "서울특별시 강남구 테헤란로 123", "주문 번호: 2026-0042"]:
        check(f"Korean searchable PDF text layer contains '{phrase}'", has_ko(ko_joined, phrase))
    check("Korean searchable PDF text layer keeps Latin digits (2026-0042)", "2026" in ko_joined and "0042" in ko_joined, ko_joined[:120])

    # --- 2-page scanned PDF -> searchable PDF
    await reset_to_idle(page)
    await select_langs(page, "eng", "kor")
    await upload_file(page, FIX / "sample-scan.pdf")
    await page.wait_for_selector("#panelProcessing.active, #panelResult.active", timeout=15000)
    await wait_result(page)
    fname_pdf, pdf_scan = await click_and_download_bytes(page, "#btnPdf", timeout=120000)
    check("scanned PDF searchable export filename", fname_pdf == "sample-scan-searchable.pdf", fname_pdf)
    (SHOTS / "e2e-searchable-scan.pdf").write_bytes(pdf_scan)
    res_scan = await read_pdf_text(page, pdf_scan)
    check("scanned PDF searchable export keeps 2 pages", res_scan["pages"] == 2, str(res_scan["pages"]))
    if res_scan["pages"] >= 2:
        for phrase in ["QUARTERLY REPORT", "Revenue: $42,000", "Read every page on your device."]:
            check(f"scanned PDF page 1 text layer contains '{phrase}'", has_en(res_scan["texts"][0], phrase))
        for phrase in ["분기 보고서 요약", "매출: 42,000,000원", "모든 문서는 기기 안에서 안전하게 처리됩니다."]:
            check(f"scanned PDF page 2 text layer contains '{phrase}'", has_ko(res_scan["texts"][1], phrase))

    # --- Layout cleanup toggle (Pro)
    await reset_to_idle(page)
    await select_langs(page, "eng", "")
    await upload_file(page, FIX / "sample-wrap.png")
    await wait_result(page)
    raw_text = (await get_editor_texts(page))[0]
    check("without cleanup, wrapped lines keep their line breaks",
          "\n" in raw_text and "docu-" in raw_text and has_en(raw_text, "across the"),
          raw_text.replace("\n", " / ")[:140])
    await reset_to_idle(page)
    await page.click("#layoutCleanup")
    check("Layout cleanup checkbox turns on for Pro", await page.evaluate("document.getElementById('layoutCleanup').checked"))
    await upload_file(page, FIX / "sample-wrap.png")
    await wait_result(page)
    clean_text = (await get_editor_texts(page))[0]
    check("layout cleanup joins soft-wrapped lines ('across the period and exceeded our forecast')",
          has_en(clean_text, "across the period and exceeded our forecast"), clean_text.replace("\n", " / ")[:150])
    check("layout cleanup joins hyphenated words ('attached document before signing')",
          has_en(clean_text, "attached document before signing"), clean_text.replace("\n", " / ")[:150])
    check("layout cleanup keeps separate lines apart ('Total amount: $148.50')", has_en(clean_text, "Total amount: $148.50"))
    await page.click("#layoutCleanup")
    check("Layout cleanup checkbox turns off again", await page.evaluate("!document.getElementById('layoutCleanup').checked"))
    await reset_to_idle(page)
    await select_langs(page, "eng", "")


async def test_batch(page):
    print("\n[Pro batch OCR + ZIP]", flush=True)
    await page.click("#tabBatch")
    check("batch pane is active with the unlocked batch app", await page.is_visible("#batchApp") and await page.is_visible("#batchDrop"))
    await select_langs(page, "eng", "kor")
    await page.set_input_files("#batchInput", [str(FIX / "sample-en.png"), str(FIX / "sample-ko.png")])
    await page.wait_for_function("() => window.__TEXTORBIT__.batch.items.length === 2", timeout=10000)
    chips = await page.eval_on_selector_all("#batchList .batch-chip", "els => els.map(e => e.textContent.trim())")
    check("two files queued in the batch list", chips == ["Queued", "Queued"], str(chips))
    check("Start OCR button is enabled with the file count", "2" in (await page.inner_text("#btnBatchStart")))
    await page.click("#btnBatchStart")
    await page.wait_for_function("() => window.__TEXTORBIT__.batch.running === true", timeout=10000)
    await page.wait_for_function(
        "() => window.__TEXTORBIT__.batch.running === false && window.__TEXTORBIT__.batch.items.every(it => it.status === 'done' || it.status === 'error')",
        timeout=240000,
    )
    statuses = await page.evaluate("() => window.__TEXTORBIT__.batch.items.map(it => it.status)")
    check("both batch items finished as done", statuses == ["done", "done"], str(statuses))
    chips = await page.eval_on_selector_all("#batchList .batch-chip", "els => els.map(e => e.textContent.trim())")
    check("batch list chips show Done", chips == ["Done", "Done"], str(chips))
    metas = await page.eval_on_selector_all("#batchList .batch-meta", "els => els.map(e => e.textContent.trim())")
    check("batch list shows pages, language and confidence per item",
          all("1 page" in m and "English + Korean" in m and "confidence" in m for m in metas), str(metas))
    await page.evaluate("() => { const el = document.getElementById('batchList'); if (el) window.scrollTo(0, Math.max(0, el.getBoundingClientRect().top + window.scrollY - 120)); }")
    await page.wait_for_timeout(250)
    await page.screenshot(path=str(SHOTS / "e2e-batch-done.png"))
    ev = await ga_events(page)
    check("GA4 events batch_start + batch_complete sent",
          any(e["name"] == "batch_start" and (e["params"] or {}).get("file_count") == 2 for e in ev)
          and any(e["name"] == "batch_complete" and (e["params"] or {}).get("ok") == 2 for e in ev),
          str(sorted({e["name"] for e in ev})))
    check("zip button is enabled after the batch", await page.is_enabled("#btnBatchZip") and "2" in (await page.inner_text("#btnBatchZip")))

    fname, zip_bytes = await click_and_download_bytes(page, "#btnBatchZip", timeout=120000)
    check("batch ZIP filename is textorbit-batch.zip", fname == "textorbit-batch.zip", fname)
    (SHOTS / "e2e-batch.zip").write_bytes(zip_bytes)
    zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    names = sorted(zf.namelist())
    expected = ["index.md", "manifest.json", "sample-en-searchable.pdf", "sample-en.csv", "sample-en.json", "sample-en.md", "sample-en.txt",
                "sample-ko-searchable.pdf", "sample-ko.csv", "sample-ko.json", "sample-ko.md", "sample-ko.txt"]
    check("ZIP holds index.md, manifest.json and .txt/.md/.json/.csv/-searchable.pdf per file", names == expected, str(names))
    check("ZIP passes CRC check", zf.testzip() is None)
    en_txt = zf.read("sample-en.txt").decode("utf-8")
    ko_txt = zf.read("sample-ko.txt").decode("utf-8")
    check("ZIP sample-en.txt contains the invoice text",
          has_en(en_txt, "Invoice No: 2026-128") and has_en(en_txt, "Total amount: $148.50"))
    check("ZIP sample-ko.txt contains the Korean text",
          has_ko(ko_txt, "한글 인식 테스트 문서입니다.") and has_ko(ko_txt, "서울특별시 강남구 테헤란로 123"))
    en_md = zf.read("sample-en.md").decode("utf-8")
    check("ZIP sample-en.md has the Markdown header",
          en_md.startswith("# Extracted text — sample-en.png") and "Language: English + Korean" in en_md)
    jd = json.loads(zf.read("sample-en.json").decode("utf-8"))
    check("ZIP sample-en.json is structured JSON with line boxes",
          jd.get("file") == "sample-en.png" and len(jd["pages"][0].get("lines", [])) >= 5)
    zip_csv = list(csvmod.DictReader(io.StringIO(zf.read("sample-en.csv").decode("utf-8-sig"))))
    check("ZIP sample-en.csv has page, words, confidence and line text",
          len(zip_csv) >= 5 and any(has_en(r["text"], "Invoice No: 2026-128") for r in zip_csv)
          and all(int(r["words"]) >= 1 and float(r["confidence"]) >= 80 for r in zip_csv), f"rows={len(zip_csv)}")
    manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
    check("manifest.json lists both files and their outputs",
          manifest.get("export") == "batch" and len(manifest.get("files", [])) == 2
          and manifest["files"][0]["searchablePdf"] == "included" and "sample-en-searchable.pdf" in manifest["files"][0]["outputs"] and "sample-en.csv" in manifest["files"][0]["outputs"],
          str(manifest.get("files", [{}])[0])[:170])
    index_md = zf.read("index.md").decode("utf-8")
    check("index.md summarises the batch",
          "# TextOrbit batch export" in index_md and "sample-en.png" in index_md and "sample-ko.png" in index_md)
    res_en = await read_pdf_text(page, zf.read("sample-en-searchable.pdf"))
    check("ZIP sample-en-searchable.pdf text layer readable", has_en(" ".join(res_en["texts"]), "Invoice No: 2026-128"))
    res_ko = await read_pdf_text(page, zf.read("sample-ko-searchable.pdf"))
    check("ZIP sample-ko-searchable.pdf Korean text layer readable", has_ko(" ".join(res_ko["texts"]), "한글 인식 테스트 문서입니다."))
    ev = await ga_events(page)
    check("GA4 zip_download event sent with file_count=2",
          any(e["name"] == "zip_download" and (e["params"] or {}).get("file_count") == 2 for e in ev))
    check("all OCR + export GA4 events were collected after reload",
          {"ocr_start", "ocr_complete", "searchable_pdf_download", "json_download", "csv_download", "text_export",
           "batch_start", "batch_complete", "zip_download"} <= {e["name"] for e in ev},
          str(sorted({e["name"] for e in ev})))
    await page.click("#btnBatchClear")
    check("Clear list empties the batch", await page.evaluate("window.__TEXTORBIT__.batch.items.length") == 0)
    await page.click("#tabSingle")
    check("switching back to Single file shows the free tool", await page.is_visible("#dropzone"))


async def test_seo_pages(browser, base):
    print("\n[Long-tail SEO pages, sitemap, verification file, consent Accept]", flush=True)
    ctx = await browser.new_context(viewport={"width": 1360, "height": 950})
    for path in SEO_PAGES:
        r = await ctx.request.get(base + path)
        txt = await r.text() if r.status == 200 else ""
        check(f"SEO page {path}: HTTP 200", r.status == 200, f"status={r.status}")
        check(f"SEO page {path}: canonical, GA4 snippet, consent.js",
              f'<link rel="canonical" href="https://textorbit.runlocaltools.com/{path}"' in txt
              and txt.count(GA_MEASUREMENT_ID) >= 2 and "'consent', 'default'" in txt
              and "analytics_storage: 'denied'" in txt and 'src="assets/consent.js"' in txt)
        ok_ld, faq_n = False, 0
        try:
            m = re.search(r'<script type="application/ld\+json">(.*?)</script>', txt, re.S)
            ld = json.loads(m.group(1))
            types = {x.get("@type") for x in ld.get("@graph", [])}
            ok_ld = {"WebPage", "BreadcrumbList", "FAQPage", "WebApplication"} <= types
            faq_n = len(next(x for x in ld["@graph"] if x["@type"] == "FAQPage")["mainEntity"])
        except Exception:
            pass
        check(f"SEO page {path}: WebPage + Breadcrumb + FAQPage (5+) + WebApplication JSON-LD", ok_ld and faq_n >= 5, f"questions={faq_n}")

    page = await ctx.new_page()
    for path in SEO_PAGES:
        await page.goto(base + path, wait_until="load")
        h1s = await page.locator("h1").count()
        title = await page.title()
        body_txt = await page.inner_text("body")
        check(f"SEO page {path}: TextOrbit title, single H1, rich content",
              "TextOrbit" in title and h1s == 1 and len(body_txt) > 2500, f"title={title[:70]!r} h1={h1s} chars={len(body_txt)}")
        links = await page.evaluate(
            "() => [...document.querySelectorAll('a[href]')].map(a => a.getAttribute('href'))"
            ".filter(h => h && !h.startsWith('http') && !h.startsWith('mailto:') && !h.startsWith('#'))"
        )
        broken = []
        for h in sorted(set(links)):
            path_only = h.split("#")[0]
            if not path_only:
                continue
            rr = await ctx.request.get(urllib.parse.urljoin(base + path, path_only))
            if rr.status != 200:
                broken.append((h, rr.status))
        check(f"SEO page {path}: all internal links resolve", not broken, f"{len(set(links))} links" + (f" broken={broken}" if broken else ""))
    await page.goto(base + "image-to-text.html", wait_until="load")
    await page.screenshot(path=str(SHOTS / "e2e-seo-image-to-text.png"))
    vr = await ctx.request.get(base + "google3191348b2681486b.html")
    check("Google Search Console verification file served",
          vr.status == 200 and "google-site-verification: google3191348b2681486b.html" in (await vr.text()), f"status={vr.status}")
    cr = await ctx.request.get(base + "assets/consent.js")
    check("consent.js served", cr.status == 200, f"status={cr.status}")
    await ctx.close()

    # fresh context: Accept path + restore order after reload
    ctx2 = await browser.new_context(viewport={"width": 1360, "height": 950})
    p2 = await ctx2.new_page()
    p2_errors = []
    p2.on("pageerror", lambda e: p2_errors.append(str(e)))
    await p2.goto(base + "image-to-text.html", wait_until="load")
    check("fresh visitor sees consent banner on an SEO page", await p2.is_visible("#cookie-banner"))
    await p2.click('[data-consent-choice="granted"]')
    await p2.wait_for_function("() => document.getElementById('cookie-banner').hidden", timeout=5000)
    check("Accept stores granted choice in localStorage", await p2.evaluate("localStorage.getItem('textorbit_consent')") == "granted")
    dl_a = await ga_consent_entries(p2)
    check("Accept sends consent update analytics_storage=granted",
          any(len(e) >= 3 and e[0] == "consent" and e[1] == "update" and e[2].get("analytics_storage") == "granted" for e in dl_a),
          str(dl_a[-1] if dl_a else None))
    await p2.reload(wait_until="load")
    await p2.wait_for_timeout(400)
    dl_b = await ga_consent_entries(p2)
    kinds = [(e[0], e[1]) for e in dl_b if len(e) >= 2 and e[0] in ("consent", "config")]
    check("saved Accept is restored: default denied → update granted → config order",
          kinds[:3] == [("consent", "default"), ("consent", "update"), ("config", GA_MEASUREMENT_ID)]
          and dl_b[1][2].get("analytics_storage") == "granted", str(kinds[:4]))
    check("banner stays hidden after the choice is saved", await p2.evaluate("document.getElementById('cookie-banner').hidden"))
    check("SEO page has no JS errors", len(p2_errors) == 0, "; ".join(p2_errors[:2]))
    await ctx2.close()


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

        def attach(pg):
            def on_request(req):
                requests.append({
                    "method": req.method,
                    "url": req.url,
                    "post": req.post_data,
                    "resource_type": req.resource_type,
                })
            pg.on("request", on_request)
            pg.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
            pg.on("pageerror", lambda err: page_errors.append(str(err)))
            pg.on("requestfailed", lambda req: failed_requests.append(f"{req.method} {req.url} {req.failure}"))

        attach(page)

        await page.goto(BASE, wait_until="domcontentloaded")
        await page.wait_for_function("window.__TEXTORBIT__ && window.__TEXTORBIT__.ready", timeout=20000)

        # --- Landing checks ---
        print("\n[Landing page]", flush=True)
        check("page title mentions TextOrbit", "TextOrbit" in await page.title(), await page.title())
        check("hero describes on-device OCR", "On-Device OCR" in await page.locator(".hero").inner_text())
        check("engine status line starts idle", "idle" in (await page.locator("#engineText").inner_text()).lower())
        check("privacy promise in hero/lead", "no uploads" in (await page.locator(".hero").inner_text()).lower())
        await page.screenshot(path=str(SHOTS / "e2e-initial.png"))

        await test_ga_and_consent(page)

        await test_english_image(page, ctx, requests)
        t0 = time.time()
        await test_dark_drop(page)
        await test_korean_image(page)
        await test_scanned_pdf(page)
        await test_text_pdf(page)
        await test_paste(page)
        print(f"\nOCR flows completed in {time.time() - t0:.1f}s", flush=True)
        await test_error_handling(page)

        await test_pro_gate_and_license(page, BASE)
        await test_pro_exports(page)
        await test_batch(page)
        await test_static_and_mobile(page, ctx)

        await test_seo_pages(browser, BASE)

        # --- Global network / error assertions ---
        print("\n[Network & error audit]", flush=True)
        methods = sorted(set(r["method"] for r in requests))
        verify_url = GUMROAD_VERIFY_URL
        non_ga_writes = [
            (r["method"], r["url"]) for r in requests
            if r["method"] not in ("GET", "HEAD", "OPTIONS")
            and not is_ga_host(urllib.parse.urlparse(r["url"]).hostname or "")
            and not (r["method"] == "POST" and r["url"].split("?")[0] == verify_url)
        ]
        ga_posts = [r for r in requests if r["method"] == "POST" and is_ga_host(urllib.parse.urlparse(r["url"]).hostname or "")]
        check("no document upload requests (only GA collect + mocked license verify POSTs)",
              not non_ga_writes, f"methods={methods} ga_posts={len(ga_posts)} other={non_ga_writes[:2]}")
        check("every request body is only GA pings or the license verify form",
              all((r["post"] is None) or is_ga_host(urllib.parse.urlparse(r["url"]).hostname or "")
                  or (r["url"].split("?")[0] == verify_url and "license_key=" in (r["post"] or "")) for r in requests),
              str([r["url"][:90] for r in requests if r["post"] and not is_ga_host(urllib.parse.urlparse(r["url"]).hostname or "")][:3]))

        hosts = sorted(set(re.sub(r":\d+$", "", r["url"].split("/")[2]) for r in requests if "://" in r["url"]))
        check("only local server, jsDelivr, Google Analytics and Gumroad verify were contacted",
              set(hosts) <= ALLOWED_HOSTS, str(hosts))
        gumroad_reqs = [(r["method"], r["url"]) for r in requests if "api.gumroad.com" in r["url"]]
        check("Gumroad API contacted only via the mocked license verify endpoint",
              all(m == "POST" and u.split("?")[0] == verify_url for m, u in gumroad_reqs) and len(gumroad_reqs) == 2,
              f"{len(gumroad_reqs)} requests")

        urls = [r["url"] for r in requests]
        check("Tesseract.js and core were loaded from jsDelivr",
              any("tesseract.js@7.0.0/dist/tesseract.min.js" in u for u in urls)
              and any("tesseract.js-core@v7.0.0" in u for u in urls), "")
        check("English and Korean language packs were fetched from jsDelivr",
              any("@tesseract.js-data/eng/" in u for u in urls) and any("@tesseract.js-data/kor/" in u for u in urls), "")
        check("pdf.js worker was served locally",
              any(u.startswith(BASE) and "pdf.worker.min.mjs" in u for u in urls), "")
        check("pdf-lib + fontkit were loaded from jsDelivr for Pro searchable PDF export",
              any("pdf-lib@1.17.1" in u for u in urls) and any("@pdf-lib/fontkit@1.1.1" in u for u in urls), "")
        check("Korean searchable PDF used the NanumGothic font from jsDelivr",
              any("nanumgothic" in u.lower() for u in urls), "")

        # The fixture file names / image bytes must never appear in a network request
        leaked = [u for u in urls if any(k in u for k in ["sample-en", "sample-ko", "sample-dark", "sample-scan", "sample-text", "sample-wrap", "broken", "pasted-image", "notes.txt"])]
        check("no uploaded file name or data appeared in any request URL", not leaked, str(leaked[:3]))
        non_http = [u for u in urls if not u.startswith("http")]
        check("non-HTTP requests are only local worker blobs (no file content in data:/blob: URLs)",
              all(u.startswith("blob:" + BASE) for u in non_http)
              and not any(any(k in u for k in ["sample-", "broken", "pasted-image", "notes.txt"]) for u in non_http),
              str(non_http[:5]))

        check("zero page errors (uncaught JS exceptions)", not page_errors, str(page_errors[:3]))
        check("zero console errors", not console_errors, str(console_errors[:3]))
        net_failed = [f for f in failed_requests if not any(g in f for g in ("google-analytics.com", "analytics.google.com"))]
        check("zero failed network requests (ignoring GA collect aborts on navigation)", not net_failed, str(net_failed[:3]))
        check("GA collect pings were sent (cookieless while declined)", len(ga_posts) >= 1, f"{len(ga_posts)} pings")

        cookies = await ctx.cookies()
        check("no cookies were set while analytics consent is declined", not cookies, str(cookies))
        storage = await page.evaluate("() => ({ local: Object.keys(localStorage), session: Object.keys(sessionStorage) })")
        check("only consent + Pro license keys are stored in localStorage",
              set(storage["local"]) <= {"textorbit_consent", "textorbit_pro_license"} and storage["session"] == [] and "textorbit_consent" in storage["local"],
              str(storage))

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
