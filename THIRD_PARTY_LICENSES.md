# Third-party licenses

TextOrbit is a static website that runs open-source OCR entirely in the browser. It bundles pdf.js and loads Tesseract.js, its WebAssembly core and Tesseract language data at runtime. Every component below is open source (Apache-2.0, or MIT for the npm language-data wrapper package), and every license permits commercial use.

| Component | Version | License | Where / how it is used | Source |
|---|---|---|---|---|
| Tesseract.js | 7.0.0 | Apache-2.0 | Main-thread library + Web Worker; loaded from jsDelivr (`cdn.jsdelivr.net/npm/tesseract.js@7.0.0`) | https://github.com/naptha/tesseract.js |
| tesseract.js-core | 7.0.0 | Apache-2.0 | WebAssembly Tesseract core; loaded from jsDelivr (`cdn.jsdelivr.net/npm/tesseract.js-core@7.0.0`) | https://github.com/naptha/tesseract.js-core |
| Tesseract OCR | 5.x (as bundled in tesseract.js-core 7) | Apache-2.0 | OCR engine inside tesseract.js-core | https://github.com/tesseract-ocr/tesseract |
| Tesseract language data (`@tesseract.js-data/*`) | 1.0.0 package / 4.0.0_best_int data | Data: Apache-2.0 (tessdata_best) · npm package: MIT | LSTM `traineddata` downloaded on demand from jsDelivr (`cdn.jsdelivr.net/npm/@tesseract.js-data/{lang}/4.0.0_best_int/{lang}.traineddata.gz`) | https://github.com/tesseract-ocr/tessdata_best, https://www.npmjs.com/org/tesseract.js-data |
| PDF.js (`pdfjs-dist`) | 5.7.284 | Apache-2.0 | Bundled locally in `assets/vendor/pdf.min.mjs` and `assets/vendor/pdf.worker.min.mjs` to render PDF pages and read embedded text layers | https://github.com/mozilla/pdf.js |

## Notes

- The full text of the Apache License 2.0 is available at https://www.apache.org/licenses/LICENSE-2.0.
- The bundled pdf.js files retain their original license header (`@licstart … Apache License, Version 2.0`).
- No non-commercial or proprietary OCR models are used.
- Fonts are not bundled; the site uses the visitor’s system font stack.
- Build/test scripts use Python, Pillow, Playwright and pypdfium2/reportlab only at development time and are not shipped to visitors.
