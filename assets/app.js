/* TextOrbit — free, private, in-browser OCR (image & scanned PDF → text).
 *
 * Engine : Tesseract.js 7 (Apache-2.0, WASM Web Worker, LSTM models)
 * PDF    : pdf.js 5 (Apache-2.0, bundled locally in ./vendor)
 *
 * Every file is decoded, rendered and recognized inside this browser tab.
 * Nothing is uploaded. The only network requests are the one-time downloads of
 * the open-source OCR engine (jsDelivr) and the language pack(s) you choose
 * (jsDelivr); both are cached by the browser afterwards.
 */

import * as pdfjsLib from './vendor/pdf.min.mjs';

pdfjsLib.GlobalWorkerOptions.workerSrc = new URL('./vendor/pdf.worker.min.mjs', import.meta.url).href;

const LANGUAGES = [
  ["afr", "Afrikaans"],
  ["sqi", "Albanian"],
  ["amh", "Amharic"],
  ["grc", "Ancient Greek"],
  ["ara", "Arabic"],
  ["asm", "Assamese"],
  ["aze", "Azerbaijani"],
  ["aze_cyrl", "Azerbaijani (Cyrillic)"],
  ["eus", "Basque"],
  ["bel", "Belarusian"],
  ["ben", "Bengali"],
  ["bos", "Bosnian"],
  ["bul", "Bulgarian"],
  ["mya", "Burmese"],
  ["cat", "Catalan"],
  ["ceb", "Cebuano"],
  ["chr", "Cherokee"],
  ["chi_sim", "Chinese (Simplified)"],
  ["chi_tra", "Chinese (Traditional)"],
  ["hrv", "Croatian"],
  ["ces", "Czech"],
  ["dan", "Danish"],
  ["nld", "Dutch"],
  ["dzo", "Dzongkha"],
  ["eng", "English"],
  ["epo", "Esperanto"],
  ["est", "Estonian"],
  ["fin", "Finnish"],
  ["fra", "French"],
  ["glg", "Galician"],
  ["kat", "Georgian"],
  ["deu", "German"],
  ["frk", "German Fraktur"],
  ["ell", "Greek"],
  ["guj", "Gujarati"],
  ["hat", "Haitian Creole"],
  ["heb", "Hebrew"],
  ["hin", "Hindi"],
  ["hun", "Hungarian"],
  ["isl", "Icelandic"],
  ["ind", "Indonesian"],
  ["iku", "Inuktitut"],
  ["gle", "Irish"],
  ["ita", "Italian"],
  ["jpn", "Japanese"],
  ["jav", "Javanese"],
  ["kan", "Kannada"],
  ["kaz", "Kazakh"],
  ["khm", "Khmer"],
  ["kor", "Korean"],
  ["kur", "Kurdish"],
  ["kir", "Kyrgyz"],
  ["lao", "Lao"],
  ["lat", "Latin"],
  ["lav", "Latvian"],
  ["lit", "Lithuanian"],
  ["mkd", "Macedonian"],
  ["msa", "Malay"],
  ["mal", "Malayalam"],
  ["mlt", "Maltese"],
  ["mar", "Marathi"],
  ["enm", "Middle English (1100–1500)"],
  ["frm", "Middle French"],
  ["nep", "Nepali"],
  ["nor", "Norwegian"],
  ["kat_old", "Old Georgian"],
  ["ita_old", "Old Italian"],
  ["spa_old", "Old Spanish"],
  ["ori", "Oriya"],
  ["pus", "Pashto"],
  ["fas", "Persian"],
  ["pol", "Polish"],
  ["por", "Portuguese"],
  ["pan", "Punjabi"],
  ["ron", "Romanian"],
  ["rus", "Russian"],
  ["san", "Sanskrit"],
  ["srp", "Serbian"],
  ["srp_latn", "Serbian (Latin)"],
  ["sin", "Sinhala"],
  ["slk", "Slovak"],
  ["slv", "Slovenian"],
  ["spa", "Spanish"],
  ["swa", "Swahili"],
  ["swe", "Swedish"],
  ["syr", "Syriac"],
  ["tgl", "Tagalog"],
  ["tgk", "Tajik"],
  ["tam", "Tamil"],
  ["tel", "Telugu"],
  ["tha", "Thai"],
  ["bod", "Tibetan"],
  ["tir", "Tigrinya"],
  ["tur", "Turkish"],
  ["ukr", "Ukrainian"],
  ["urd", "Urdu"],
  ["uig", "Uyghur"],
  ["uzb", "Uzbek"],
  ["uzb_cyrl", "Uzbek (Cyrillic)"],
  ["vie", "Vietnamese"],
  ["cym", "Welsh"],
  ["yid", "Yiddish"],
];

const POPULAR = [
  'eng', 'kor', 'jpn', 'chi_sim', 'chi_tra', 'spa', 'fra', 'deu', 'ita', 'por',
  'rus', 'ara', 'hin', 'vie', 'tha', 'tur', 'pol', 'nld', 'ukr', 'ind',
];
const LANG_NAME = Object.fromEntries(LANGUAGES);

const TESSERACT_VERSION = '7.0.0';
const TESSERACT_CDN = `https://cdn.jsdelivr.net/npm/tesseract.js@${TESSERACT_VERSION}/dist/tesseract.min.js`;
const MAX_FILE_BYTES = 100 * 1024 * 1024;
const MAX_IMAGE_PIXELS = 4200; // cap the long side we send to OCR (memory safety)

class UserError extends Error {
  constructor(message) { super(message); this.name = 'UserError'; }
}
class CancelledError extends Error {
  constructor() { super('cancelled'); this.name = 'CancelledError'; }
}

const $ = (sel) => document.querySelector(sel);

const els = {
  // panels / states
  panelIdle: $('#panelIdle'),
  panelProcessing: $('#panelProcessing'),
  panelResult: $('#panelResult'),
  panelError: $('#panelError'),
  // language controls
  langPrimary: $('#langPrimary'),
  langSecondary: $('#langSecondary'),
  layoutMode: $('#layoutMode'),
  // idle
  dropzone: $('#dropzone'),
  fileInput: $('#fileInput'),
  btnChoose: $('#btnChoose'),
  btnPaste: $('#btnPaste'),
  // processing
  procFile: $('#procFile'),
  procTitle: $('#procTitle'),
  procThumb: $('#procThumb'),
  btnCancel: $('#btnCancel'),
  stepLoad: $('#stepLoad'),
  stepPrep: $('#stepPrep'),
  stepOcr: $('#stepOcr'),
  stepLoadLabel: $('#stepLoadLabel'),
  stepOcrLabel: $('#stepOcrLabel'),
  stepLoadMeta: $('#stepLoadMeta'),
  stepPrepMeta: $('#stepPrepMeta'),
  stepOcrMeta: $('#stepOcrMeta'),
  loadFill: $('#loadFill'),
  ocrFill: $('#ocrFill'),
  // result
  resultTitle: $('#resultTitle'),
  resultMeta: $('#resultMeta'),
  resultWarning: $('#resultWarning'),
  pageList: $('#pageList'),
  resultStats: $('#resultStats'),
  btnCopy: $('#btnCopy'),
  btnTxt: $('#btnTxt'),
  btnMd: $('#btnMd'),
  btnNew: $('#btnNew'),
  // error
  errorMsg: $('#errorMsg'),
  btnRetry: $('#btnRetry'),
  btnErrorNew: $('#btnErrorNew'),
  // misc
  engineDot: $('#engineDot'),
  engineText: $('#engineText'),
  toast: $('#toast'),
  navToggle: $('#navToggle'),
  siteNav: $('#siteNav'),
};

const state = {
  phase: 'idle',          // idle | processing | result | error
  runId: 0,
  worker: null,
  workerLangs: null,
  pages: [],
  meta: null,
  file: null,
  cancelRequested: false,
  recognize: null,        // { page, total }
  avgConfidence: null,
  startTime: 0,
  toastTimer: null,
};

let tesseractPromise = null;

/* ------------------------------------------------------------------ */
/* Boot                                                                */
/* ------------------------------------------------------------------ */

populateLanguageSelects();
els.langPrimary.addEventListener('change', () => { updateEngineLine(); syncSecondaryOptions(); });
els.langSecondary.addEventListener('change', updateEngineLine);
bindEvents();
updateEngineLine();
window.__TEXTORBIT__ = { name: 'TextOrbit', version: '1.0.0', engine: `tesseract.js ${TESSERACT_VERSION}`, ready: true };

function populateLanguageSelects() {
  const popularSet = new Set(POPULAR);
  const rest = LANGUAGES.filter(([code]) => !popularSet.has(code));
  const selects = [
    { el: els.langPrimary, placeholder: null },
    { el: els.langSecondary, placeholder: 'None — single language' },
  ];
  for (const { el, placeholder } of selects) {
    if (!el) continue;
    el.innerHTML = '';
    if (placeholder) {
      const o = document.createElement('option');
      o.value = '';
      o.textContent = placeholder;
      el.append(o);
    }
    const gPopular = document.createElement('optgroup');
    gPopular.label = 'Popular languages';
    for (const code of POPULAR) {
      const o = document.createElement('option');
      o.value = code;
      o.textContent = LANG_NAME[code];
      gPopular.append(o);
    }
    const gAll = document.createElement('optgroup');
    gAll.label = `All languages (${LANGUAGES.length})`;
    for (const [code, name] of rest) {
      const o = document.createElement('option');
      o.value = code;
      o.textContent = name;
      gAll.append(o);
    }
    el.append(gPopular, gAll);
  }
  els.langPrimary.value = 'eng';
  els.langSecondary.value = '';
  syncSecondaryOptions();
}

function syncSecondaryOptions() {
  // Keep every option selectable (some language pairs are valid), but hide a
  // duplicate of the primary language from the "second language" list.
  const primary = els.langPrimary.value;
  for (const opt of els.langSecondary.options) {
    if (!opt.value) continue;
    opt.disabled = opt.value === primary;
  }
  if (els.langSecondary.value === primary) els.langSecondary.value = '';
}

function getLangs() {
  const langs = [];
  for (const code of [els.langPrimary.value, els.langSecondary.value]) {
    if (code && !langs.includes(code)) langs.push(code);
  }
  return langs.length ? langs : ['eng'];
}

function langLabel(codes) {
  const list = Array.isArray(codes) ? codes : String(codes).split('+');
  return list.map((c) => LANG_NAME[c] || c).join(' + ');
}

function updateEngineLine() {
  const sel = getLangs();
  const key = sel.join('+');
  let cls = '';
  let text;
  if (state.phase === 'processing') {
    cls = 'busy';
    text = `Recognizing on your device · ${langLabel(sel)}`;
  } else if (state.worker && state.workerLangs === key) {
    cls = 'ready';
    text = `OCR engine ready · ${langLabel(sel)} (cached on this device)`;
  } else if (state.worker) {
    cls = 'ready';
    text = `OCR engine cached for ${langLabel(state.workerLangs)} — ${langLabel(sel)} loads once on the next file`;
  } else {
    text = 'OCR engine idle — loads on your first file (the language pack is cached after)';
  }
  els.engineDot.className = 'dot' + (cls ? ' ' + cls : '');
  els.engineText.textContent = text;
}

/* ------------------------------------------------------------------ */
/* UI helpers                                                          */
/* ------------------------------------------------------------------ */

function showPanel(name) {
  const panels = {
    idle: els.panelIdle,
    processing: els.panelProcessing,
    result: els.panelResult,
    error: els.panelError,
  };
  for (const [key, el] of Object.entries(panels)) {
    if (el) el.classList.toggle('active', key === name);
  }
}

function markStep(name, status) {
  const el = { load: els.stepLoad, prep: els.stepPrep, ocr: els.stepOcr }[name];
  if (!el) return;
  el.classList.remove('active', 'done', 'error');
  if (status) el.classList.add(status);
}

function setSettingsDisabled(disabled) {
  if (els.langPrimary) els.langPrimary.disabled = disabled;
  if (els.langSecondary) els.langSecondary.disabled = disabled;
  if (els.layoutMode) els.layoutMode.disabled = disabled;
}

function getLayoutMode() {
  const v = els.layoutMode && els.layoutMode.value ? els.layoutMode.value : '6';
  return ['3', '4', '6', '11'].includes(v) ? v : '6';
}

function showToast(message) {
  if (!els.toast) return;
  els.toast.textContent = message;
  els.toast.classList.add('show');
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => els.toast.classList.remove('show'), 2800);
}

function formatNumber(n) {
  return Number(n).toLocaleString('en-US');
}

function countWords(text) {
  const t = text.trim();
  if (!t) return 0;
  return t.split(/\s+/).filter(Boolean).length;
}

function roundConfidence(v) {
  const n = Number(v);
  return Number.isFinite(n) ? Math.max(0, Math.min(100, Math.round(n))) : null;
}

function normalizeOcrText(raw) {
  return String(raw || '')
    .replace(/\r\n?/g, '\n')
    .replace(/\f/g, '\n')
    .replace(/[ \t]+$/gm, '')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

function resetProcessingUI(file, kind, langs) {
  els.procFile.textContent = `${file.name || 'pasted-image'} · ${kind === 'pdf' ? 'PDF' : 'Image'} · ${langLabel(langs)}`;
  els.procTitle.textContent = 'Preparing…';
  els.procThumb.removeAttribute('src');
  els.procThumb.hidden = true;
  if (els.procThumb.parentElement) els.procThumb.parentElement.hidden = true;
  els.procThumb.parentElement?.classList.remove('thumb-pdf');
  markStep('load', 'active');
  markStep('prep', null);
  markStep('ocr', null);
  els.stepLoadLabel.innerHTML = 'Loading OCR engine &amp; language pack <small class="step-note">(one-time download, cached after)</small>';
  els.stepLoadMeta.textContent = '0%';
  els.loadFill.style.width = '0%';
  els.loadFill.classList.remove('indeterminate');
  els.stepPrepMeta.textContent = '';
  els.stepOcrLabel.textContent = 'Recognizing text on your device';
  els.stepOcrMeta.textContent = '';
  els.ocrFill.style.width = '0%';
  els.ocrFill.classList.remove('indeterminate');
  els.btnCancel.disabled = false;
  els.btnCancel.textContent = 'Cancel';
}

/* ------------------------------------------------------------------ */
/* Engine (Tesseract.js worker)                                        */
/* ------------------------------------------------------------------ */

function ensureTesseract() {
  if (window.Tesseract) return Promise.resolve(window.Tesseract);
  if (!tesseractPromise) {
    tesseractPromise = new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = TESSERACT_CDN;
      script.async = true;
      script.crossOrigin = 'anonymous';
      script.onload = () => {
        if (window.Tesseract) resolve(window.Tesseract);
        else { tesseractPromise = null; reject(new UserError('Couldn’t start the OCR engine. Reload the page and try again.')); }
      };
      script.onerror = () => {
        tesseractPromise = null;
        reject(new UserError('Couldn’t download the OCR engine. Check your internet connection, then try again.'));
      };
      document.head.appendChild(script);
    });
  }
  return tesseractPromise;
}

function handleWorkerLog(m) {
  if (state.phase !== 'processing') return;
  const p = typeof m.progress === 'number' ? Math.max(0, Math.min(1, m.progress)) : 0;
  const pct = Math.round(p * 100);
  switch (m.status) {
    case 'loading tesseract core':
      setLoadProgress(Math.round(p * 18), `Loading OCR engine… ${pct}%`);
      break;
    case 'initializing tesseract':
      setLoadProgress(20, 'Starting the OCR engine…');
      break;
    case 'loading language traineddata': {
      const overall = 22 + Math.round(p * 73);
      setLoadProgress(overall, `Loading ${langLabel(getLangs())} language pack… ${pct}%`);
      break;
    }
    case 'initializing api':
      setLoadProgress(97, 'Preparing the recognizer…');
      break;
    case 'recognizing text':
      updateRecognizingProgress(p);
      break;
    default:
      break;
  }
}

function setLoadProgress(pct, label) {
  const v = Math.max(0, Math.min(100, pct));
  els.loadFill.style.width = `${v}%`;
  els.stepLoadMeta.textContent = `${v}%`;
  if (label) els.stepLoadLabel.textContent = label;
}

function setOcrProgress(pct, label) {
  const v = Math.max(0, Math.min(100, pct));
  els.ocrFill.style.width = `${v}%`;
  els.stepOcrMeta.textContent = `${Math.round(v)}%`;
  if (label) els.stepOcrLabel.textContent = label;
}

function updateRecognizingProgress(p) {
  const r = state.recognize;
  if (!r) return;
  const overall = ((r.page + p) / r.total) * 100;
  const pct = Math.round(p * 100);
  const label = r.total > 1
    ? `Recognizing page ${r.page + 1} of ${r.total}… ${pct}%`
    : `Recognizing text… ${pct}%`;
  setOcrProgress(overall, label);
}

async function ensureWorker(langs, runId) {
  const key = langs.join('+');
  if (state.worker && state.workerLangs === key) {
    markStep('load', 'done');
    els.loadFill.style.width = '100%';
    els.stepLoadMeta.textContent = 'Cached';
    return state.worker;
  }
  if (state.worker) {
    try { await state.worker.terminate(); } catch (e) { /* ignore */ }
    state.worker = null;
    state.workerLangs = null;
  }
  markStep('load', 'active');
  setLoadProgress(0, `Loading OCR engine & ${langLabel(langs)} language pack…`);
  let Tesseract;
  try {
    Tesseract = await ensureTesseract();
  } catch (err) {
    throw err instanceof UserError ? err : new UserError('Couldn’t load the OCR engine. Check your internet connection and try again.');
  }
  if (state.runId !== runId || state.cancelRequested) throw new CancelledError();
  let worker;
  try {
    worker = await Tesseract.createWorker(key, 1, {
      logger: handleWorkerLog,
      errorHandler: (e) => console.warn('[TextOrbit] Tesseract worker:', e),
    });
  } catch (err) {
    console.error('[TextOrbit] worker creation failed:', err);
    throw new UserError('Couldn’t load the OCR engine or language pack. Check your internet connection and try again.');
  }
  if (state.runId !== runId || state.cancelRequested) {
    try { await worker.terminate(); } catch (e) { /* ignore */ }
    throw new CancelledError();
  }
  state.worker = worker;
  state.workerLangs = key;
  markStep('load', 'done');
  els.loadFill.style.width = '100%';
  els.stepLoadMeta.textContent = 'Ready';
  return worker;
}

/* ------------------------------------------------------------------ */
/* Input handling                                                      */
/* ------------------------------------------------------------------ */

const IMAGE_EXT = /\.(png|jpe?g|webp|gif|bmp|avif)$/i;
const IMAGE_TYPES = new Set(['image/png', 'image/jpeg', 'image/webp', 'image/gif', 'image/bmp', 'image/avif']);

function classifyFile(file) {
  if (!file) return null;
  const type = String(file.type || '').toLowerCase();
  const name = String(file.name || '');
  if (type === 'application/pdf' || /\.pdf$/i.test(name)) return 'pdf';
  if (type === 'image/svg+xml' || /\.svg$/i.test(name)) return null;
  if (IMAGE_TYPES.has(type) || IMAGE_EXT.test(name)) return 'image';
  return null;
}

function bindEvents() {
  // File picker
  els.btnChoose?.addEventListener('click', (e) => { e.stopPropagation(); els.fileInput.click(); });
  els.dropzone?.addEventListener('click', (e) => { if (!e.target.closest('button')) els.fileInput.click(); });
  els.dropzone?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); els.fileInput.click(); }
  });
  els.fileInput?.addEventListener('change', () => {
    const file = els.fileInput.files && els.fileInput.files[0];
    els.fileInput.value = '';
    if (file) startFile(file);
  });

  // Paste button (uses the async Clipboard API when the browser allows it)
  els.btnPaste?.addEventListener('click', async (e) => {
    e.stopPropagation();
    try {
      if (navigator.clipboard && typeof navigator.clipboard.read === 'function') {
        const items = await navigator.clipboard.read();
        for (const item of items) {
          for (const type of item.types) {
            if (!type.startsWith('image/') && type !== 'application/pdf') continue;
            const blob = await item.getType(type);
            const ext = type === 'application/pdf' ? 'pdf' : (type.split('/')[1] || 'png').replace('jpeg', 'jpg');
            const file = new File([blob], type === 'application/pdf' ? 'pasted.pdf' : `pasted-image.${ext}`, { type });
            if (classifyFile(file)) { startFile(file); return; }
          }
        }
        showToast('No image or PDF found on the clipboard.');
      } else {
        showToast('Press Ctrl+V (⌘+V on Mac) to paste an image.');
      }
    } catch (err) {
      showToast('Press Ctrl+V (⌘+V on Mac) to paste an image from your clipboard.');
    }
  });

  // Ctrl/⌘+V paste anywhere outside form fields
  window.addEventListener('paste', (e) => {
    if (e.target && e.target.closest && e.target.closest('textarea, input, [contenteditable="true"]')) return;
    if (state.phase === 'processing') return;
    const data = e.clipboardData;
    if (!data) return;
    const files = [];
    if (data.items) {
      for (const item of data.items) {
        if (item.kind === 'file') {
          const f = item.getAsFile();
          if (f) files.push(f);
        }
      }
    }
    if (!files.length && data.files) {
      for (const f of data.files) files.push(f);
    }
    const file = files.find((f) => classifyFile(f));
    if (file) {
      e.preventDefault();
      const named = file.name && file.name !== 'image.png'
        ? file
        : new File([file], `pasted-image.${(file.type.split('/')[1] || 'png').replace('jpeg', 'jpg')}`, { type: file.type });
      startFile(named);
    }
  });

  // Drag & drop
  const prevent = (e) => { e.preventDefault(); e.stopPropagation(); };
  window.addEventListener('dragover', (e) => { if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) prevent(e); });
  window.addEventListener('drop', (e) => {
    if (!e.dataTransfer) return;
    prevent(e);
    els.dropzone.classList.remove('dragover');
    if (state.phase === 'processing') return;
    const files = Array.from(e.dataTransfer.files || []);
    const file = files.find((f) => classifyFile(f));
    if (file) startFile(file);
    else if (files.length) showToast('Unsupported file — choose a PNG, JPG, WebP image or a PDF.');
  });
  els.dropzone?.addEventListener('dragenter', (e) => { e.preventDefault(); els.dropzone.classList.add('dragover'); });
  els.dropzone?.addEventListener('dragover', (e) => { e.preventDefault(); els.dropzone.classList.add('dragover'); });
  els.dropzone?.addEventListener('dragleave', (e) => {
    if (!els.dropzone.contains(e.relatedTarget)) els.dropzone.classList.remove('dragover');
  });

  // Processing / result / error buttons
  els.btnCancel?.addEventListener('click', cancelProcessing);
  els.btnNew?.addEventListener('click', resetToIdle);
  els.btnErrorNew?.addEventListener('click', resetToIdle);
  els.btnRetry?.addEventListener('click', () => { if (state.file && state.phase === 'error') startFile(state.file); });
  els.btnCopy?.addEventListener('click', copyText);
  els.btnTxt?.addEventListener('click', () => downloadText('txt'));
  els.btnMd?.addEventListener('click', () => downloadText('md'));

  // Mobile navigation
  if (els.navToggle && els.siteNav) {
    els.navToggle.addEventListener('click', () => {
      const open = els.siteNav.classList.toggle('open');
      els.navToggle.setAttribute('aria-expanded', String(open));
    });
    els.siteNav.querySelectorAll('a').forEach((a) => a.addEventListener('click', () => {
      els.siteNav.classList.remove('open');
      els.navToggle.setAttribute('aria-expanded', 'false');
    }));
  }

  window.addEventListener('beforeunload', () => {
    const w = state.worker;
    state.worker = null;
    if (w) { try { w.terminate(); } catch (e) { /* ignore */ } }
  });
}

/* ------------------------------------------------------------------ */
/* Main pipeline                                                       */
/* ------------------------------------------------------------------ */

async function startFile(file) {
  if (state.phase === 'processing') return;
  const kind = classifyFile(file);
  if (!kind) {
    showToast('Unsupported file — choose a PNG, JPG, WebP image or a PDF.');
    return;
  }
  if (file.size > MAX_FILE_BYTES) {
    showToast('That file is larger than 100 MB. Try a smaller file.');
    return;
  }
  const named = file.name ? file : new File([file], 'pasted-image.png', { type: file.type || 'image/png' });
  const langs = getLangs();
  state.runId += 1;
  const runId = state.runId;
  state.file = named;
  state.cancelRequested = false;
  state.pages = [];
  state.meta = null;
  state.avgConfidence = null;
  state.phase = 'processing';
  state.startTime = performance.now();
  state.recognize = null;

  resetProcessingUI(named, kind, langs);
  setSettingsDisabled(true);
  showPanel('processing');
  updateEngineLine();

  try {
    const worker = await ensureWorker(langs, runId);
    if (state.runId !== runId) throw new CancelledError();
    try {
      await worker.setParameters({ tessedit_pageseg_mode: getLayoutMode() });
    } catch (e) { /* keep the engine default if the parameter is rejected */ }

    let pages = [];

    if (kind === 'image') {
      markStep('prep', 'active');
      els.stepPrepMeta.textContent = 'Decoding image…';
      const prepared = await prepareImageFile(named);
      if (state.runId !== runId) throw new CancelledError();
      showThumb(prepared.thumb);
      els.stepPrepMeta.textContent = `${prepared.width}×${prepared.height} ready${prepared.inverted ? ' · dark background inverted' : ''}`;
      markStep('prep', 'done');

      markStep('ocr', 'active');
      state.recognize = { page: 0, total: 1 };
      setOcrProgress(0, 'Recognizing text… 0%');
      els.procTitle.textContent = 'Extracting text…';
      const data = await worker.recognize(prepared.canvas);
      const text = normalizeOcrText(data.data.text);
      pages.push({
        label: 'Extracted text',
        source: 'ocr',
        confidence: roundConfidence(data.data.confidence),
        text,
        words: countWords(text),
      });
    } else {
      markStep('prep', 'active');
      els.stepPrepMeta.textContent = 'Opening PDF…';
      let pdf;
      try {
        const bytes = new Uint8Array(await named.arrayBuffer());
        pdf = await pdfjsLib.getDocument({ data: bytes }).promise;
      } catch (err) {
        console.warn('[TextOrbit] PDF open failed:', err);
        throw new UserError('Couldn’t open this PDF. It may be damaged or password-protected.');
      }
      if (state.runId !== runId) { try { await pdf.destroy(); } catch (e) {} throw new CancelledError(); }
      const numPages = pdf.numPages;
      els.stepPrepMeta.textContent = `${numPages} page${numPages === 1 ? '' : 's'} · rendered on your device`;
      markStep('prep', 'done');
      markStep('ocr', 'active');

      for (let i = 1; i <= numPages; i += 1) {
        if (state.runId !== runId) break;
        state.recognize = { page: i - 1, total: numPages };
        setOcrProgress(((i - 1) / numPages) * 100, `Reading page ${i} of ${numPages}…`);
        const page = await pdf.getPage(i);
        const embedded = await extractEmbeddedText(page);
        if (embedded && embedded.length >= 20) {
          pages.push({
            label: `Page ${i}`,
            source: 'pdf',
            confidence: null,
            text: embedded,
            words: countWords(embedded),
          });
          setOcrProgress((i / numPages) * 100, `Page ${i} of ${numPages} · text layer found`);
          continue;
        }
        const canvas = await renderPdfPage(page);
        if (i === 1 && !els.procThumb.getAttribute('src')) showThumb(makeThumb(canvas), true);
        setOcrProgress(((i - 1) / numPages) * 100, `Recognizing page ${i} of ${numPages}… 0%`);
        const data = await worker.recognize(canvas);
        if (state.runId !== runId) break;
        const text = normalizeOcrText(data.data.text);
        pages.push({
          label: `Page ${i}`,
          source: 'ocr',
          confidence: roundConfidence(data.data.confidence),
          text,
          words: countWords(text),
        });
        canvas.width = 0;
        canvas.height = 0;
      }
      try { await pdf.destroy(); } catch (e) { /* ignore */ }
      if (state.runId !== runId) throw new CancelledError();
    }

    if (state.runId !== runId) throw new CancelledError();
    markStep('ocr', 'done');
    els.ocrFill.style.width = '100%';
    els.stepOcrMeta.textContent = 'Done';

    state.pages = pages;
    state.meta = {
      file: named.name || 'pasted-image',
      kind,
      langs,
      elapsed: (performance.now() - state.startTime) / 1000,
      pageCount: pages.length,
    };
    state.phase = 'result';
    setSettingsDisabled(false);
    renderResult();
    showPanel('result');
    updateEngineLine();
  } catch (err) {
    if (err instanceof CancelledError || state.cancelRequested || state.runId !== runId) {
      if (state.phase === 'processing') resetToIdle();
      return;
    }
    if (err instanceof UserError) console.warn('[TextOrbit]', err.message);
    else console.error('[TextOrbit] processing failed:', err);
    state.phase = 'error';
    setSettingsDisabled(false);
    els.errorMsg.textContent = err instanceof UserError
      ? err.message
      : 'Something went wrong while reading this file. Try again, or choose another file.';
    showPanel('error');
    updateEngineLine();
  }
}

async function cancelProcessing() {
  if (state.phase !== 'processing') return;
  state.cancelRequested = true;
  state.runId += 1;
  els.btnCancel.disabled = true;
  els.btnCancel.textContent = 'Cancelling…';
  const w = state.worker;
  state.worker = null;
  state.workerLangs = null;
  if (w) { try { await w.terminate(); } catch (e) { /* ignore */ } }
  resetToIdle();
  showToast('Cancelled');
}

function resetToIdle() {
  state.phase = 'idle';
  state.pages = [];
  state.meta = null;
  state.recognize = null;
  state.file = null;
  state.cancelRequested = false;
  state.avgConfidence = null;
  setSettingsDisabled(false);
  if (els.pageList) els.pageList.innerHTML = '';
  showPanel('idle');
  updateEngineLine();
}

/* ------------------------------------------------------------------ */
/* Image + PDF preparation                                             */
/* ------------------------------------------------------------------ */

function showThumb(dataUrl, isPdf = false) {
  if (!dataUrl) return;
  els.procThumb.src = dataUrl;
  els.procThumb.hidden = false;
  if (els.procThumb.parentElement) {
    els.procThumb.parentElement.hidden = false;
    els.procThumb.parentElement.classList.toggle('thumb-pdf', isPdf);
  }
}

function makeThumb(canvas, maxWidth = 560) {
  const scale = Math.min(1, maxWidth / canvas.width);
  const c = document.createElement('canvas');
  c.width = Math.max(1, Math.round(canvas.width * scale));
  c.height = Math.max(1, Math.round(canvas.height * scale));
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, c.width, c.height);
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(canvas, 0, 0, c.width, c.height);
  return c.toDataURL('image/jpeg', 0.82);
}

function invertIfDark(canvas, ctx) {
  // Sample a small copy to estimate average luminance.
  const sw = 32;
  const sh = Math.max(1, Math.round((32 * canvas.height) / canvas.width));
  const sample = document.createElement('canvas');
  sample.width = sw;
  sample.height = sh;
  const sctx = sample.getContext('2d', { willReadFrequently: true });
  sctx.drawImage(canvas, 0, 0, sw, sh);
  const d = sctx.getImageData(0, 0, sw, sh).data;
  let lum = 0;
  let light = 0;
  const n = d.length / 4;
  for (let i = 0; i < d.length; i += 4) {
    const l = 0.2126 * d[i] + 0.7152 * d[i + 1] + 0.0722 * d[i + 2];
    lum += l;
    if (l > 180) light += 1;
  }
  lum /= n;
  if (lum < 95 && light / n > 0.015) {
    // Light text on a dark background → invert so the OCR engine sees dark ink on paper.
    const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
    const px = img.data;
    for (let i = 0; i < px.length; i += 4) {
      px[i] = 255 - px[i];
      px[i + 1] = 255 - px[i + 1];
      px[i + 2] = 255 - px[i + 2];
    }
    ctx.putImageData(img, 0, 0);
    return true;
  }
  return false;
}

async function prepareImageFile(file) {
  let bitmap;
  try {
    bitmap = await createImageBitmap(file);
  } catch (err) {
    throw new UserError('Couldn’t read this image. Make sure it is a valid PNG, JPG or WebP file.');
  }
  const ow = bitmap.width;
  const oh = bitmap.height;
  if (!ow || !oh) throw new UserError('This image appears to be empty.');
  const longSide = Math.max(ow, oh);
  let scale = 1;
  if (longSide < 1400) scale = Math.min(2.5, 1400 / longSide);
  if (longSide * scale > MAX_IMAGE_PIXELS) scale = MAX_IMAGE_PIXELS / longSide;
  const w = Math.max(1, Math.round(ow * scale));
  const h = Math.max(1, Math.round(oh * scale));
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'high';
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, w, h); // flatten transparent PNGs onto white paper
  ctx.drawImage(bitmap, 0, 0, w, h);
  try { bitmap.close(); } catch (e) { /* ignore */ }
  const inverted = invertIfDark(canvas, ctx);
  return { canvas, width: w, height: h, thumb: makeThumb(canvas), inverted };
}

async function extractEmbeddedText(page) {
  try {
    const content = await page.getTextContent();
    let out = '';
    for (const item of content.items) {
      if (typeof item.str !== 'string') continue;
      out += item.str;
      out += item.hasEOL ? '\n' : ' ';
    }
    return out
      .replace(/[ \t]+\n/g, '\n')
      .replace(/\n{3,}/g, '\n\n')
      .replace(/[ \t]{2,}/g, ' ')
      .trim();
  } catch (err) {
    return '';
  }
}

async function renderPdfPage(page) {
  const base = page.getViewport({ scale: 1 });
  let scale = 200 / 72; // ≈200 DPI for crisp glyphs
  let width = base.width * scale;
  if (width < 1000) scale = Math.min(4, (scale * 1000) / width);
  width = base.width * scale;
  if (width > 1800) scale = (scale * 1800) / width;
  const viewport = page.getViewport({ scale });
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.floor(viewport.width));
  canvas.height = Math.max(1, Math.floor(viewport.height));
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  await page.render({ canvasContext: ctx, viewport, background: '#ffffff' }).promise;
  invertIfDark(canvas, ctx);
  return canvas;
}

/* ------------------------------------------------------------------ */
/* Result rendering, copy & downloads                                  */
/* ------------------------------------------------------------------ */

function renderResult() {
  const m = state.meta;
  if (!m) return;
  els.resultTitle.textContent = 'Text extracted';
  els.resultMeta.textContent = `${m.file} · ${m.pageCount} page${m.pageCount === 1 ? '' : 's'} · ${langLabel(m.langs)} · ${m.elapsed.toFixed(1)}s`;

  els.pageList.innerHTML = '';
  state.pages.forEach((p, index) => {
    const card = document.createElement('article');
    card.className = 'page-card';
    card.dataset.page = String(index + 1);

    const head = document.createElement('div');
    head.className = 'page-card-head';
    const label = document.createElement('span');
    label.className = 'page-label';
    label.textContent = p.label;
    const badge = document.createElement('span');
    badge.className = 'page-badge';
    if (p.source === 'pdf') {
      badge.textContent = 'PDF text layer · no OCR needed';
      badge.classList.add('is-textlayer');
    } else if (p.confidence != null) {
      badge.textContent = `OCR · ${p.confidence}% confidence`;
      if (p.confidence < 70) badge.classList.add('is-low');
    } else {
      badge.textContent = 'OCR';
    }
    head.append(label, badge);

    const ta = document.createElement('textarea');
    ta.className = 'page-text';
    ta.spellcheck = false;
    ta.wrap = 'soft';
    ta.setAttribute('aria-label', `${p.label} extracted text`);
    ta.value = p.text;
    ta.rows = Math.min(18, Math.max(6, p.text.split('\n').length + 1));
    ta.addEventListener('input', () => {
      p.text = ta.value;
      p.words = countWords(ta.value);
      updateResultStats();
    });
    card.append(head, ta);
    els.pageList.append(card);
  });

  const totalText = state.pages.map((p) => p.text).join('');
  const allEmpty = totalText.trim().length === 0;
  const ocrPages = state.pages.filter((p) => p.source === 'ocr' && p.confidence != null);
  state.avgConfidence = ocrPages.length
    ? Math.round(ocrPages.reduce((a, p) => a + p.confidence, 0) / ocrPages.length)
    : null;

  const warnings = [];
  if (allEmpty) {
    warnings.push('No text was detected. Check that the image is sharp and has good contrast, and that the selected language matches the text.');
  } else if (state.avgConfidence != null && state.avgConfidence < 70) {
    warnings.push(`Low confidence (${state.avgConfidence}%). Try a sharper image, a larger crop, or a different language.`);
  }
  els.resultWarning.hidden = warnings.length === 0;
  els.resultWarning.textContent = warnings.join(' ');

  els.btnCopy.disabled = allEmpty;
  els.btnTxt.disabled = allEmpty;
  els.btnMd.disabled = allEmpty;
  updateResultStats();
}


function combinedText() {
  if (!state.pages.length) return '';
  if (state.pages.length === 1) return state.pages[0].text.trim();
  return state.pages
    .map((p, i) => `--- Page ${i + 1} ---\n${p.text.trim()}`)
    .join('\n\n')
    .trim();
}

function updateResultStats() {
  if (!state.meta) return;
  const text = combinedText();
  const chars = text.length;
  const words = countWords(text);
  const avg = state.avgConfidence;
  const pages = state.meta.pageCount;
  const stats = [
    [avg != null ? `${avg}%` : 'PDF text', avg != null ? ' confidence' : ''],
    [formatNumber(words), ' words'],
    [formatNumber(chars), ' characters'],
    [`${state.meta.elapsed.toFixed(1)}s`, ''],
    [langLabel(state.meta.langs), ''],
    [`${pages}`, ` page${pages === 1 ? '' : 's'}`],
  ];
  els.resultStats.innerHTML = '';
  for (const [value, suffix] of stats) {
    const wrap = document.createElement('span');
    wrap.className = 'stat-val';
    const strong = document.createElement('strong');
    strong.textContent = value;
    wrap.append(strong);
    if (suffix) wrap.append(document.createTextNode(suffix));
    els.resultStats.append(wrap);
  }
}

async function copyText() {
  const text = combinedText();
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    showToast('Text copied to clipboard');
  } catch (err) {
    try {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand('copy');
      ta.remove();
      showToast(ok ? 'Text copied to clipboard' : 'Couldn’t copy automatically — select the text and press Ctrl+C.');
    } catch (e) {
      showToast('Couldn’t copy automatically — select the text and press Ctrl+C.');
    }
  }
}

function safeBaseName(name) {
  const base = String(name || 'text').replace(/\.[^.]+$/, '');
  const cleaned = base.replace(/[^\w\u00C0-\uFFFF.-]+/g, '-').replace(/^-+|-+$/g, '');
  return (cleaned || 'text').slice(0, 60);
}

function buildMarkdown() {
  const m = state.meta;
  const avg = state.avgConfidence;
  const metaBits = [`Language: ${langLabel(m.langs)}`, `${m.pageCount} page${m.pageCount === 1 ? '' : 's'}`];
  if (avg != null) metaBits.push(`${avg}% average confidence`);
  const header = `# Extracted text — ${m.file}\n\n_${metaBits.join(' · ')} · Extracted with TextOrbit, 100% in the browser_\n\n`;
  if (state.pages.length === 1) return header + state.pages[0].text.trim() + '\n';
  return header + state.pages.map((p, i) => `## Page ${i + 1}\n\n${p.text.trim()}\n`).join('\n');
}

function downloadText(kind) {
  if (!state.meta) return;
  const content = kind === 'md' ? buildMarkdown() : combinedText() + '\n';
  if (!content.trim()) return;
  const filename = `${safeBaseName(state.meta.file)}-ocr.${kind}`;
  const mime = kind === 'md' ? 'text/markdown;charset=utf-8' : 'text/plain;charset=utf-8';
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.rel = 'noopener';
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
  showToast(`Downloaded ${filename}`);
}
