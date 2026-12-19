# TextOrbit — Free On-Device OCR (Image & Scanned PDF → Text)

**Live site:** https://2chil.github.io/TextOrbit/

TextOrbit extracts editable text from images, screenshots and multi-page scanned PDFs entirely inside your browser. No uploads, no sign-up, no watermark, no daily limit — just text you can copy or download as `.txt` / `.md`. Optional **TextOrbit Pro** (batch files, searchable PDF export, layout cleanup) is planned as a one-time $9 upgrade and is not on sale yet.

![TextOrbit social preview](assets/og-image.png)

## What it does

- **Input:** drag & drop, file picker, or clipboard paste (`Ctrl/⌘ + V`). Images: PNG, JPG, WebP, GIF, BMP, AVIF. Documents: multi-page scanned PDFs (any page count). Up to 100 MB.
- **Languages:** all 102 Tesseract language packs, including English, Korean, Japanese, Chinese (Simplified & Traditional), Spanish, French, German, Italian, Portuguese, Russian, Arabic, Hindi, Vietnamese, Thai, Turkish, Polish, Dutch, Swedish, Ukrainian and Indonesian. Optional second language for mixed documents (e.g. Korean + English).
- **Pre-processing:** small images are upscaled (to ~1400 px long side, max 2.5×; capped at 4200 px), transparent PNGs are flattened onto white, and dark-background screenshots are detected and inverted automatically.
- **PDF:** `pdf.js` opens the file locally; pages that already have an embedded text layer are read directly, scanned pages are rendered at ≈200 DPI and OCRed one by one, with no page limit.
- **Output:** editable text box per page, confidence badge per page (warns below 70%), word/character/time statistics, one-click copy, `.txt` and Markdown (`.md`) download.
- **First run:** downloads the OCR engine + the language pack(s) you choose (typically 2–10 MB) from jsDelivr with a visible progress bar; they are cached in the browser (IndexedDB) for later visits.
- **Privacy:** no analytics, no cookies, no ads, no accounts. The only network requests are static site files plus the one-time engine/language downloads.

## Engine & licenses (commercial use OK)

| Component | License | Notes |
|---|---|---|
| [Tesseract.js](https://github.com/naptha/tesseract.js) `7.0.0` | Apache-2.0 | Loaded from `https://cdn.jsdelivr.net/npm/tesseract.js@7.0.0/dist/tesseract.min.js` |
| [tesseract.js-core](https://github.com/naptha/tesseract.js-core) `7.0.0` | Apache-2.0 | WebAssembly core, loaded from jsDelivr |
| Tesseract OCR + `tessdata_best` LSTM language data (`@tesseract.js-data/*` `4.0.0_best_int`) | Data: Apache-2.0 · npm package: MIT | Downloaded per language from jsDelivr (e.g. eng ≈ 2.9 MB, kor ≈ 1.5 MB, jpn ≈ 2.0 MB) |
| [pdf.js](https://mozilla.github.io/pdf.js/) (`pdfjs-dist`) `5.7.284` | Apache-2.0 | Bundled locally in `assets/vendor/pdf.min.mjs` + `pdf.worker.min.mjs` |

See [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

## Privacy

Files are decoded, rendered and recognized in the browser tab and are never uploaded. Network requests are limited to GitHub Pages (static files) and jsDelivr (OCR engine + language packs). There is no analytics or advertising code. Details: [privacy.html](privacy.html).

## Repository layout

```
index.html              Tool (language picker, dropzone, progress, results) + landing page
faq.html                Full FAQ (15 Q&A + FAQPage JSON-LD)
about.html              Story, technology, languages, limits, roadmap
privacy.html            Privacy policy (no uploads, cache, network requests)
404.html                Not-found page
assets/app.js           OCR pipeline (image prep, pdf.js rendering, Tesseract worker pool, results, downloads)
assets/style.css        Dark emerald/lime theme (no external fonts or CSS libraries)
assets/favicon.svg      Logo
assets/og-image.png     1200×630 social preview
assets/vendor/          Bundled pdf.js 5.7.284 (pdf.min.mjs, pdf.worker.min.mjs)
robots.txt, sitemap.xml, .nojekyll
tests/make_fixtures.py  Generates the synthetic English / Korean / PDF fixtures
tests/fixtures/         sample-en.png, sample-ko.png, sample-dark.png, sample-scan.pdf, sample-text.pdf
tests/e2e.py            Local end-to-end test (headless Chromium + real OCR)
tests/test_live.py      Live smoke test against GitHub Pages
```

## Run locally

The site is fully static. Serve the folder and open it:

```bash
cd site
python3 -m http.server 8080
# http://127.0.0.1:8080/
```

An internet connection is needed on the first run (OCR engine + language pack from jsDelivr); after that they are cached.

## End-to-end test

`tests/e2e.py` starts a local server, launches headless Chromium (Playwright), generates/loads real text images and a 2-page scanned PDF, runs the real Tesseract OCR in the browser, and checks the extracted text, downloads, clipboard copy, error handling and network activity.

```bash
# from the site/ directory (repo root)
LD_LIBRARY_PATH=/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu python3 tests/e2e.py
```

`tests/test_live.py` runs the same real OCR checks against the deployed GitHub Pages URL.

```bash
LD_LIBRARY_PATH=/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu python3 tests/test_live.py
```

## Testing notes

- `tests/make_fixtures.py` renders the fixtures with Pillow using the system fonts Noto Sans CJK KR / Liberation Sans. Fixtures are committed so the tests do not depend on fonts.
- The local test checks every request: methods must all be `GET` (upload count = 0), and hosts must be limited to the local server + `cdn.jsdelivr.net`.
