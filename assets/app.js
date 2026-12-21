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
const APP_VERSION = '1.2.0';

/* ---------- TextOrbit Pro (Gumroad lifetime license) ---------- */
const GUMROAD_PRODUCT_URL = 'https://2chil.gumroad.com/l/textorbit-pro';
const GUMROAD_PRODUCT_ID = '4CqHMaAMf9tUBnldG-Sh3w==';
const GUMROAD_VERIFY_URL = 'https://api.gumroad.com/v2/licenses/verify';
const PRO_STORAGE_KEY = 'textorbit_pro_license';
const PRO_RECHECK_MS = 7 * 24 * 3600 * 1000;
const BATCH_LIMIT = 30;

/* ---------- Searchable PDF export (loaded from jsDelivr on demand) ---------- */
const PDFLIB_URL = 'https://cdn.jsdelivr.net/npm/pdf-lib@1.17.1/dist/pdf-lib.min.js';
const FONTKIT_URL = 'https://cdn.jsdelivr.net/npm/@pdf-lib/fontkit@1.1.1/dist/fontkit.umd.min.js';
const PDF_FONTS = {
  hangul: 'https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/nanumgothic/NanumGothic-Regular.ttf',
  jp: 'https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/notosansjp/NotoSansJP%5Bwght%5D.ttf',
  sc: 'https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/notosanssc/NotoSansSC%5Bwght%5D.ttf',
  tc: 'https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/notosanstc/NotoSansTC%5Bwght%5D.ttf',
  noto: 'https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/notosans/NotoSans%5Bwdth,wght%5D.ttf',
};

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
  // mode tabs / settings
  tabSingle: $('#tabSingle'),
  tabBatch: $('#tabBatch'),
  paneSingle: $('#paneSingle'),
  paneBatch: $('#paneBatch'),
  layoutCleanup: $('#layoutCleanup'),
  cleanupProPill: $('#cleanupProPill'),
  // result Pro exports
  btnPdf: $('#btnPdf'),
  btnJson: $('#btnJson'),
  btnCsv: $('#btnCsv'),
  pdfProPill: $('#pdfProPill'),
  jsonProPill: $('#jsonProPill'),
  csvProPill: $('#csvProPill'),
  // batch
  batchProPill: $('#batchProPill'),
  batchLocked: $('#batchLocked'),
  batchApp: $('#batchApp'),
  batchBuy: $('#batchBuy'),
  batchActivate: $('#batchActivate'),
  batchDrop: $('#batchDrop'),
  btnBatchChoose: $('#btnBatchChoose'),
  batchInput: $('#batchInput'),
  batchIncludePdf: $('#batchIncludePdf'),
  btnBatchClear: $('#btnBatchClear'),
  btnBatchStart: $('#btnBatchStart'),
  btnBatchZip: $('#btnBatchZip'),
  batchProgress: $('#batchProgress'),
  batchFillBar: $('#batchFillBar'),
  batchProgressText: $('#batchProgressText'),
  btnBatchCancel: $('#btnBatchCancel'),
  batchList: $('#batchList'),
  // Pro section / modal
  proBuyBtn: $('#proBuyBtn'),
  proActivateBtn: $('#proActivateBtn'),
  proState: $('#proState'),
  proStateText: $('#proStateText'),
  proModal: $('#proModal'),
  btnProClose: $('#btnProClose'),
  modalBuyBtn: $('#modalBuyBtn'),
  licenseKeyInput: $('#licenseKeyInput'),
  btnActivate: $('#btnActivate'),
  licenseStatus: $('#licenseStatus'),
  modalActivate: $('#modalActivate'),
  modalActive: $('#modalActive'),
  modalActiveKey: $('#modalActiveKey'),
  btnDeactivate: $('#btnDeactivate'),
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
  workerLogger: null,     // per-flow Tesseract logger (single file vs batch)
};

let tesseractPromise = null;

/* ---------- Pro license state ---------- */
let pro = { active: false, key: '', email: '', activatedAt: 0, checkedAt: 0 };
let revalidatedThisLoad = false;

/* ---------- Batch queue state ---------- */
const batch = {
  items: [],
  running: false,
  zipBusy: false,
  runId: 0,
  cancelRequested: false,
  cur: null,
  seq: 0,
  phase: 'ocr',
  loadProgress: 0,
  engineLabel: '',
};

/* ------------------------------------------------------------------ */
/* Boot                                                                */
/* ------------------------------------------------------------------ */

populateLanguageSelects();
els.langPrimary.addEventListener('change', () => { updateEngineLine(); syncSecondaryOptions(); });
els.langSecondary.addEventListener('change', updateEngineLine);
bindEvents();
initPro();
updateEngineLine();
window.__TEXTORBIT__ = { name: 'TextOrbit', version: APP_VERSION, engine: `tesseract.js ${TESSERACT_VERSION}`, ready: true, state, batch, track };
Object.defineProperty(window.__TEXTORBIT__, 'pro', { get: () => pro });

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

async function ensureWorkerCore(langs, isCancelled, hooks = {}) {
  const key = langs.join('+');
  if (state.worker && state.workerLangs === key) {
    hooks.onCached?.();
    return state.worker;
  }
  if (state.worker) {
    try { await state.worker.terminate(); } catch (e) { /* ignore */ }
    state.worker = null;
    state.workerLangs = null;
  }
  hooks.onLoadStart?.();
  let Tesseract;
  try {
    Tesseract = await ensureTesseract();
  } catch (err) {
    throw err instanceof UserError ? err : new UserError('Couldn’t load the OCR engine. Check your internet connection and try again.');
  }
  if (isCancelled()) throw new CancelledError();
  let worker;
  try {
    worker = await Tesseract.createWorker(key, 1, {
      logger: (m) => { if (state.workerLogger) state.workerLogger(m); },
      errorHandler: (e) => console.warn('[TextOrbit] Tesseract worker:', e),
    });
  } catch (err) {
    console.error('[TextOrbit] worker creation failed:', err);
    throw new UserError('Couldn’t load the OCR engine or language pack. Check your internet connection and try again.');
  }
  if (isCancelled()) {
    try { await worker.terminate(); } catch (e) { /* ignore */ }
    throw new CancelledError();
  }
  state.worker = worker;
  state.workerLangs = key;
  hooks.onLoaded?.();
  return worker;
}

async function ensureWorker(langs, runId) {
  const key = langs.join('+');
  if (state.worker && state.workerLangs === key) {
    markStep('load', 'done');
    els.loadFill.style.width = '100%';
    els.stepLoadMeta.textContent = 'Cached';
    return state.worker;
  }
  return ensureWorkerCore(langs, () => state.runId !== runId || state.cancelRequested, {
    onLoadStart: () => {
      markStep('load', 'active');
      setLoadProgress(0, `Loading OCR engine & ${langLabel(langs)} language pack…`);
    },
    onLoaded: () => {
      markStep('load', 'done');
      els.loadFill.style.width = '100%';
      els.stepLoadMeta.textContent = 'Ready';
    },
  });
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
    if (isBatchMode()) return;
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
    els.batchDrop?.classList.remove('dragover');
    const dropped = Array.from(e.dataTransfer.files || []);
    if (isBatchMode()) {
      if (dropped.length) {
        if (pro.active) addBatchFiles(dropped);
        else openProModal('batch_drop');
      }
      return;
    }
    if (state.phase === 'processing') return;
    const file = dropped.find((f) => classifyFile(f));
    if (file) startFile(file);
    else if (dropped.length) showToast('Unsupported file — choose a PNG, JPG, WebP image or a PDF.');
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
  els.btnPdf?.addEventListener('click', downloadSearchablePdf);
  els.btnJson?.addEventListener('click', downloadJson);
  els.btnCsv?.addEventListener('click', downloadCsv);

  // Mode tabs (Single file / Batch OCR)
  els.tabSingle?.addEventListener('click', () => switchMode('single'));
  els.tabBatch?.addEventListener('click', () => switchMode('batch'));
  document.querySelectorAll('[data-switch-single]').forEach((a) => a.addEventListener('click', () => switchMode('single')));

  // Pro license UI
  document.querySelectorAll('[data-open-pro]').forEach((b) => b.addEventListener('click', () => openProModal('activate_button')));
  document.querySelectorAll('[data-pro-buy]').forEach((a) => a.addEventListener('click', () => {
    const location = a.dataset.proBuy || 'unknown';
    track('pro_upgrade_click', { location });
    track('pro_cta_click', { location, cta: 'buy' });
  }));
  els.btnProClose?.addEventListener('click', closeProModal);
  els.proModal?.addEventListener('click', (e) => { if (e.target === els.proModal) closeProModal(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && els.proModal && !els.proModal.hidden) closeProModal(); });
  els.btnActivate?.addEventListener('click', () => activateLicense(els.licenseKeyInput?.value || ''));
  els.licenseKeyInput?.addEventListener('keydown', (e) => { if (e.key === 'Enter') activateLicense(els.licenseKeyInput.value); });
  els.btnDeactivate?.addEventListener('click', () => deactivatePro(false));
  els.layoutCleanup?.addEventListener('change', () => {
    if (els.layoutCleanup.checked && !pro.active) {
      els.layoutCleanup.checked = false;
      openProModal('layout_cleanup');
    }
  });

  // Batch OCR UI
  els.btnBatchChoose?.addEventListener('click', (e) => { e.stopPropagation(); els.batchInput?.click(); });
  els.batchDrop?.addEventListener('click', (e) => { if (!e.target.closest('button')) els.batchInput?.click(); });
  els.batchDrop?.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); els.batchInput?.click(); } });
  els.batchInput?.addEventListener('change', () => {
    const files = Array.from(els.batchInput.files || []);
    els.batchInput.value = '';
    if (files.length) addBatchFiles(files);
  });
  els.batchDrop?.addEventListener('dragenter', (e) => { e.preventDefault(); els.batchDrop.classList.add('dragover'); });
  els.batchDrop?.addEventListener('dragover', (e) => { e.preventDefault(); els.batchDrop.classList.add('dragover'); });
  els.batchDrop?.addEventListener('dragleave', (e) => { if (!els.batchDrop.contains(e.relatedTarget)) els.batchDrop.classList.remove('dragover'); });
  els.batchDrop?.addEventListener('drop', (e) => { els.batchDrop.classList.remove('dragover'); });
  els.btnBatchClear?.addEventListener('click', clearBatch);
  els.btnBatchStart?.addEventListener('click', startBatch);
  els.btnBatchZip?.addEventListener('click', downloadBatchZip);
  els.btnBatchCancel?.addEventListener('click', cancelBatch);
  els.batchList?.addEventListener('click', (e) => {
    const btn = e.target.closest ? e.target.closest('[data-remove]') : null;
    if (!btn || batch.running) return;
    batch.items = batch.items.filter((it) => String(it.id) !== btn.dataset.remove);
    renderBatchList();
    updateBatchUI();
  });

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
  state.workerLogger = handleWorkerLog;

  resetProcessingUI(named, kind, langs);
  setSettingsDisabled(true);
  showPanel('processing');
  updateEngineLine();
  track('ocr_start', { kind, lang: langs.join('+'), pro: !!pro.active });

  try {
    const worker = await ensureWorker(langs, runId);
    if (state.runId !== runId) throw new CancelledError();
    try {
      await worker.setParameters({ tessedit_pageseg_mode: getLayoutMode() });
    } catch (e) { /* keep the engine default if the parameter is rejected */ }

    const hooks = {
      onPrep: (status, text) => {
        if (status === 'active') markStep('prep', 'active');
        if (text != null) els.stepPrepMeta.textContent = text;
        if (status === 'done') markStep('prep', 'done');
      },
      onThumb: (thumb, isPdf) => showThumb(thumb, isPdf),
      onFirstPdfThumb: (thumb) => { if (!els.procThumb.getAttribute('src')) showThumb(thumb, true); },
      onOcrStart: () => markStep('ocr', 'active'),
      onPagesKnown: (total) => { els.stepPrepMeta.textContent = `${total} page${total === 1 ? '' : 's'} · rendered on your device`; },
      onPageStart: (i, total) => {
        state.recognize = { page: i, total };
        if (total > 1) setOcrProgress((i / total) * 100, `Reading page ${i + 1} of ${total}…`);
        else { setOcrProgress(0, 'Recognizing text… 0%'); els.procTitle.textContent = 'Extracting text…'; }
      },
      onPageEmbedded: (i, total) => { setOcrProgress(((i + 1) / total) * 100, `Page ${i + 1} of ${total} · text layer found`); },
      onPageRenderStart: (i, total) => { if (total > 1) setOcrProgress((i / total) * 100, `Recognizing page ${i + 1} of ${total}… 0%`); },
    };

    const { pages, sourcePdfBytes } = await ocrFile(named, kind, {
      worker, langs,
      isCancelled: () => state.runId !== runId || state.cancelRequested,
      hooks,
    });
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
      sourcePdfBytes: kind === 'pdf' ? sourcePdfBytes : null,
    };
    state.phase = 'result';
    setSettingsDisabled(false);
    renderResult();
    showPanel('result');
    updateEngineLine();
    track('ocr_complete', {
      kind, pages: pages.length, seconds: Number(state.meta.elapsed.toFixed(1)),
      confidence: state.avgConfidence == null ? '' : state.avgConfidence,
      lang: langs.join('+'), pro: !!pro.active,
    });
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
  if (els.btnPdf) els.btnPdf.disabled = allEmpty;
  if (els.btnJson) els.btnJson.disabled = allEmpty;
  if (els.btnCsv) els.btnCsv.disabled = allEmpty;
  updateResultStats();
}


function combinePagesText(pages) {
  if (!pages || !pages.length) return '';
  if (pages.length === 1) return pages[0].text.trim();
  return pages
    .map((p, i) => `--- Page ${i + 1} ---\n${p.text.trim()}`)
    .join('\n\n')
    .trim();
}

function combinedText() {
  return combinePagesText(state.pages);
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
  track('copy_text', { pages: state.pages.length, pro: false });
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

function averageConfidence(pages) {
  const ocrPages = pages.filter((p) => p.source === 'ocr' && p.confidence != null);
  return ocrPages.length
    ? Math.round(ocrPages.reduce((a, p) => a + p.confidence, 0) / ocrPages.length)
    : null;
}

function buildMarkdownFor(pages, meta) {
  const avg = averageConfidence(pages);
  const metaBits = [`Language: ${langLabel(meta.langs)}`, `${pages.length} page${pages.length === 1 ? '' : 's'}`];
  if (avg != null) metaBits.push(`${avg}% average confidence`);
  const header = `# Extracted text — ${meta.file}\n\n_${metaBits.join(' · ')} · Extracted with TextOrbit, 100% in the browser_\n\n`;
  if (pages.length === 1) return header + pages[0].text.trim() + '\n';
  return header + pages.map((p, i) => `## Page ${i + 1}\n\n${p.text.trim()}\n`).join('\n');
}

function buildMarkdown() {
  return buildMarkdownFor(state.pages, state.meta);
}

function triggerLinkDownload(url, filename) {
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.rel = 'noopener';
  document.body.appendChild(a);
  a.click();
  a.remove();
}

function triggerBlobDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  triggerLinkDownload(url, filename);
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

function downloadText(kind) {
  if (!state.meta) return;
  const content = kind === 'md' ? buildMarkdown() : combinedText() + '\n';
  if (!content.trim()) return;
  const filename = `${safeBaseName(state.meta.file)}-ocr.${kind}`;
  const mime = kind === 'md' ? 'text/markdown;charset=utf-8' : 'text/plain;charset=utf-8';
  triggerBlobDownload(new Blob([content], { type: mime }), filename);
  track(kind === 'md' ? 'download_md' : 'download_txt', { pages: state.pages.length, pro: false });
  track('text_export', { format: kind, pages: state.pages.length, pro: false });
  showToast(`Downloaded ${filename}`);
}

/* ==========================================================
   Analytics + Pro + Batch + Searchable PDF
   ========================================================== */

function track(name, params) {
  try {
    if (typeof window.gtag === 'function') window.gtag('event', name, params || {});
  } catch { /* analytics must never break the tool */ }
}

/* ---------- Layout cleanup (Pro) ---------- */
function cleanupEnabled() {
  return !!(pro.active && els.layoutCleanup && els.layoutCleanup.checked);
}

function cleanupLayoutText(text) {
  let t = String(text || '');
  // 1) join hyphenated line breaks: "exam-\nple" or "exam-\n\nple" → "example"
  t = t.replace(/(\p{Ll})[-\u2010\u2011]\n+(\p{Ll})/gu, '$1$2');
  // 2) join soft-wrapped lines inside a paragraph: previous line has no sentence end,
  //    next line starts with a lowercase letter and is not a bullet/heading
  t = t.replace(/([^\n.!?:;。！？…"”’)\]])\n+(?![-•*#>])(\p{Ll})/gu, '$1 $2');
  // 3) collapse runs of blank lines
  return t.replace(/\n{3,}/g, '\n\n').trim();
}

function cleanupLayoutIfEnabled(raw) {
  return cleanupEnabled() ? cleanupLayoutText(raw) : raw;
}

/* ---------- OCR line boxes (for searchable PDF and JSON) ---------- */
function extractOcrLines(data) {
  const lines = [];
  const blocks = (data && data.blocks) || [];
  for (const block of blocks) {
    for (const para of block.paragraphs || []) {
      for (const line of para.lines || []) {
        const text = String(line.text || '').replace(/\n+$/g, '').replace(/\s+$/g, '');
        if (!text) continue;
        const bb = line.bbox || {};
        if (![bb.x0, bb.y0, bb.x1, bb.y1].every((v) => Number.isFinite(v))) continue;
        const bl = line.baseline;
        lines.push({
          text,
          confidence: roundConfidence(line.confidence),
          bbox: { x0: bb.x0, y0: bb.y0, x1: bb.x1, y1: bb.y1 },
          baseline: bl && Number.isFinite(bl.y0) ? { x0: bl.x0, y0: bl.y0, x1: bl.x1, y1: bl.y1 } : null,
        });
      }
    }
  }
  return lines;
}

function makeJpegDataUrl(canvas) {
  try { return canvas.toDataURL('image/jpeg', 0.86); } catch (e) { return null; }
}

/* ---------- Shared OCR pipeline (single file + batch) ---------- */
async function ocrFile(file, kind, { worker, langs, isCancelled, hooks = {} }) {
  const cancelled = () => (typeof isCancelled === 'function' ? isCancelled() : false);
  const pages = [];
  let sourcePdfBytes = null;

  if (kind === 'image') {
    hooks.onPrep?.('active', 'Decoding image…');
    const prepared = await prepareImageFile(file);
    if (cancelled()) throw new CancelledError();
    hooks.onThumb?.(prepared.thumb, false);
    hooks.onPrep?.('done', `${prepared.width}×${prepared.height} ready${prepared.inverted ? ' · dark background inverted' : ''}`);
    hooks.onOcrStart?.();
    hooks.onPageStart?.(0, 1);
    const data = await worker.recognize(prepared.canvas, {}, { blocks: true, text: true });
    if (cancelled()) throw new CancelledError();
    const raw = normalizeOcrText(data.data.text);
    const text = cleanupLayoutIfEnabled(raw);
    const jpegDataUrl = makeJpegDataUrl(prepared.canvas);
    const pageObj = {
      label: 'Extracted text',
      source: 'ocr',
      confidence: roundConfidence(data.data.confidence),
      text,
      rawText: raw,
      words: countWords(text),
      width: prepared.width,
      height: prepared.height,
      lines: extractOcrLines(data.data),
      jpegDataUrl,
    };
    pages.push(pageObj);
    try { prepared.canvas.width = 0; prepared.canvas.height = 0; } catch (e) { /* ignore */ }
    hooks.onPageDone?.(0, 1, pageObj);
    return { pages, sourcePdfBytes };
  }

  // ---- PDF ----
  hooks.onPrep?.('active', 'Opening PDF…');
  let pdf;
  try {
    const rawBytes = new Uint8Array(await file.arrayBuffer());
    sourcePdfBytes = rawBytes.slice(); // untouched copy for the searchable PDF export
    pdf = await pdfjsLib.getDocument({ data: rawBytes }).promise;
  } catch (err) {
    console.warn('[TextOrbit] PDF open failed:', err);
    throw new UserError('Couldn’t open this PDF. It may be damaged or password-protected.');
  }
  if (cancelled()) { try { await pdf.destroy(); } catch (e) { /* ignore */ } throw new CancelledError(); }
  const numPages = pdf.numPages;
  hooks.onPagesKnown?.(numPages);
  hooks.onPrep?.('done', `${numPages} page${numPages === 1 ? '' : 's'} · rendered on your device`);
  hooks.onOcrStart?.();

  for (let i = 1; i <= numPages; i += 1) {
    if (cancelled()) break;
    hooks.onPageStart?.(i - 1, numPages);
    const page = await pdf.getPage(i);
    const embedded = await extractEmbeddedText(page);
    if (embedded && embedded.length >= 20) {
      pages.push({
        label: `Page ${i}`,
        source: 'pdf',
        confidence: null,
        text: embedded,
        rawText: embedded,
        words: countWords(embedded),
        width: 0,
        height: 0,
        lines: null,
        jpegDataUrl: null,
      });
      hooks.onPageEmbedded?.(i - 1, numPages);
      continue;
    }
    const canvas = await renderPdfPage(page);
    if (i === 1) hooks.onFirstPdfThumb?.(makeThumb(canvas));
    hooks.onPageRenderStart?.(i - 1, numPages);
    const data = await worker.recognize(canvas, {}, { blocks: true, text: true });
    if (cancelled()) { try { canvas.width = 0; canvas.height = 0; } catch (e) { /* ignore */ } break; }
    const raw = normalizeOcrText(data.data.text);
    const text = cleanupLayoutIfEnabled(raw);
    const pageObj = {
      label: `Page ${i}`,
      source: 'ocr',
      confidence: roundConfidence(data.data.confidence),
      text,
      rawText: raw,
      words: countWords(text),
      width: canvas.width,
      height: canvas.height,
      lines: extractOcrLines(data.data),
      jpegDataUrl: null,
    };
    pages.push(pageObj);
    try { canvas.width = 0; canvas.height = 0; } catch (e) { /* ignore */ }
    hooks.onPageDone?.(i - 1, numPages, pageObj);
  }
  try { await pdf.destroy(); } catch (e) { /* ignore */ }
  if (cancelled()) throw new CancelledError();
  return { pages, sourcePdfBytes };
}

/* ---------- Searchable PDF (pdf-lib + fontkit from jsDelivr) ---------- */
let pdfLibPromise = null;
let fontkitPromise = null;
const fontBytesCache = new Map();

function loadExternalScript(src) {
  return new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[data-textorbit-src="${src}"]`);
    if (existing && existing.dataset.loaded === '1') { resolve(); return; }
    const s = document.createElement('script');
    s.src = src;
    s.async = true;
    s.crossOrigin = 'anonymous';
    s.dataset.textorbitSrc = src;
    s.onload = () => { s.dataset.loaded = '1'; resolve(); };
    s.onerror = () => {
      s.remove();
      reject(new UserError('Couldn’t download the PDF export library. Check your internet connection and try again.'));
    };
    document.head.appendChild(s);
  });
}

async function ensurePdfLib() {
  if (window.PDFLib) return window.PDFLib;
  if (!pdfLibPromise) {
    pdfLibPromise = (async () => {
      await loadExternalScript(PDFLIB_URL);
      if (!window.PDFLib) throw new UserError('Couldn’t load the PDF export library.');
      return window.PDFLib;
    })().catch((err) => { pdfLibPromise = null; throw err; });
  }
  return pdfLibPromise;
}

async function ensureFontkit() {
  if (window.fontkit) return window.fontkit;
  if (!fontkitPromise) {
    fontkitPromise = (async () => {
      await loadExternalScript(FONTKIT_URL);
      if (!window.fontkit) throw new UserError('Couldn’t load the font engine for searchable PDF export.');
      return window.fontkit;
    })().catch((err) => { fontkitPromise = null; throw err; });
  }
  return fontkitPromise;
}

async function loadFontBytes(key) {
  if (fontBytesCache.has(key)) return fontBytesCache.get(key);
  let res;
  try { res = await fetch(PDF_FONTS[key]); } catch (e) { res = null; }
  if (!res || !res.ok) throw new UserError('Couldn’t download the font needed for the searchable text layer. Check your internet connection.');
  const bytes = new Uint8Array(await res.arrayBuffer());
  fontBytesCache.set(key, bytes);
  return bytes;
}

function pickScriptFontKey(text, langs) {
  if (/[\uAC00-\uD7A3\u1100-\u11FF\u3130-\u318F]/.test(text)) return 'hangul';
  if (/[\u3040-\u30FF\u31F0-\u31FF]/.test(text)) return 'jp';
  if (/[\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF]/.test(text)) {
    if (Array.isArray(langs)) {
      if (langs.includes('chi_tra') && !langs.includes('chi_sim')) return 'tc';
      if (langs.includes('chi_sim')) return 'sc';
      if (langs.includes('jpn')) return 'jp';
    }
    return 'sc';
  }
  if (/[\u0400-\u04FF\u0370-\u03FF]/.test(text)) return 'noto';
  return 'hangul';
}

async function buildSearchablePdf({ sourcePdfBytes, pages, title, langs }) {
  const { PDFDocument, StandardFonts } = await ensurePdfLib();
  const isPdfSource = !!(sourcePdfBytes && sourcePdfBytes.length);
  let doc;
  if (isPdfSource) {
    try { doc = await PDFDocument.load(sourcePdfBytes); }
    catch (err) { throw new UserError('Couldn’t read this PDF for export. It may be damaged or password-protected.'); }
  } else {
    doc = await PDFDocument.create();
  }
  const helv = await doc.embedFont(StandardFonts.Helvetica);
  let fontkitReady = false;
  const fontCache = { hangul: null, jp: null, sc: null, tc: null, noto: null };

  async function getFont(key) {
    if (fontCache[key]) return fontCache[key];
    if (!fontkitReady) { doc.registerFontkit(await ensureFontkit()); fontkitReady = true; }
    const bytes = await loadFontBytes(key);
    const f = await doc.embedFont(bytes, { subset: true });
    fontCache[key] = f;
    return f;
  }

  function canEncodeHelvetica(text) {
    try { helv.encodeText(text); return true; } catch (e) { return false; }
  }

  let ocrPagesOverlaid = 0;
  for (let i = 0; i < pages.length; i += 1) {
    const p = pages[i];
    if (p.source !== 'ocr' || !p.lines || !p.lines.length) continue;
    let page;
    let pageH;
    let pxPerPtX;
    let pxPerPtY;
    if (isPdfSource) {
      page = doc.getPage(i);
      const size = page.getSize();
      pageH = size.height;
      pxPerPtX = p.width / size.width;
      pxPerPtY = p.height / size.height;
    } else {
      page = doc.addPage([p.width, p.height]);
      pageH = p.height;
      pxPerPtX = 1;
      pxPerPtY = 1;
      if (p.jpegDataUrl) {
        try {
          const bin = await (await fetch(p.jpegDataUrl)).arrayBuffer();
          const img = await doc.embedJpg(new Uint8Array(bin));
          page.drawImage(img, { x: 0, y: 0, width: p.width, height: p.height });
        } catch (e) { /* page without background image — text layer still added */ }
      }
    }
    for (const line of p.lines) {
      const text = String(line.text || '').replace(/\s+/g, ' ').trim();
      if (!text) continue;
      const bb = line.bbox;
      const heightPx = Math.max(4, bb.y1 - bb.y0);
      const size = Math.max(4, Math.min(96, (heightPx / pxPerPtY) * 0.86));
      const x = Math.max(0, bb.x0 / pxPerPtX);
      const baselinePx = line.baseline && Number.isFinite(line.baseline.y0) ? line.baseline.y0 : bb.y1;
      const y = pageH - baselinePx / pxPerPtY;
      try {
        let font = helv;
        if (!canEncodeHelvetica(text)) font = await getFont(pickScriptFontKey(text, langs));
        page.drawText(text, { x, y, size, font, opacity: 0 });
      } catch (err) {
        try {
          const font = await getFont(pickScriptFontKey(text, langs));
          page.drawText(text, { x, y, size, font, opacity: 0 });
        } catch (e2) { /* skip a line that cannot be encoded so the export still succeeds */ }
      }
    }
    ocrPagesOverlaid += 1;
  }

  try {
    doc.setTitle(title || 'TextOrbit OCR');
    doc.setProducer('TextOrbit Pro (in-browser OCR)');
    doc.setCreator('TextOrbit');
  } catch (e) { /* metadata is optional */ }
  const bytes = await doc.save();
  return { bytes, ocrPagesOverlaid };
}

function buildJsonFor(pages, meta, avgConfidence) {
  return JSON.stringify({
    app: 'TextOrbit',
    version: APP_VERSION,
    exportedAt: new Date().toISOString(),
    file: meta.file,
    kind: meta.kind,
    languages: meta.langs,
    pageCount: pages.length,
    averageConfidence: avgConfidence == null ? null : avgConfidence,
    pages: pages.map((p, i) => ({
      page: i + 1,
      label: p.label,
      source: p.source === 'pdf' ? 'embedded_text' : 'ocr',
      confidence: p.confidence == null ? null : p.confidence,
      words: countWords(p.text),
      characters: p.text.length,
      text: p.text,
      lines: (p.lines || []).map((l) => ({ text: l.text, confidence: l.confidence, bbox: l.bbox })),
    })),
  }, null, 2);
}

function downloadJson() {
  if (!state.meta || !state.pages.length) return;
  if (!requirePro('json_export')) return;
  const content = buildJsonFor(state.pages, state.meta, state.avgConfidence);
  const filename = `${safeBaseName(state.meta.file)}-ocr.json`;
  triggerBlobDownload(new Blob([content], { type: 'application/json;charset=utf-8' }), filename);
  track('json_download', { pages: state.pages.length, pro: true });
  track('text_export', { format: 'json', pages: state.pages.length, pro: true });
  showToast(`Downloaded ${filename}`);
}

/* ---------- Structured CSV export (Pro) ---------- */
function csvCell(value) {
  const s = value == null ? '' : String(value);
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

function buildCsvFor(pages, meta, avgConfidence) {
  const rows = [[
    'file', 'page', 'line', 'source', 'words', 'confidence', 'x0', 'y0', 'x1', 'y1', 'text',
  ]];
  pages.forEach((p, i) => {
    const source = p.source === 'pdf' ? 'embedded_text' : 'ocr';
    const lines = (p.lines && p.lines.length)
      ? p.lines
      : [{ text: p.text, confidence: p.confidence, bbox: null }];
    lines.forEach((l, li) => {
      const b = l.bbox || {};
      const lineText = String(l.text || '').replace(/\r?\n+/g, ' ').trim();
      const conf = l.confidence != null ? l.confidence : (p.confidence != null ? p.confidence : '');
      rows.push([
        meta.file, i + 1, li + 1, source, countWords(lineText), conf,
        b.x0 == null ? '' : Math.round(b.x0), b.y0 == null ? '' : Math.round(b.y0),
        b.x1 == null ? '' : Math.round(b.x1), b.y1 == null ? '' : Math.round(b.y1), lineText,
      ]);
    });
  });
  return '\uFEFF' + rows.map((r) => r.map(csvCell).join(',')).join('\r\n') + '\r\n';
}

function downloadCsv() {
  if (!state.meta || !state.pages.length) return;
  if (!requirePro('csv_export')) return;
  const content = buildCsvFor(state.pages, state.meta, state.avgConfidence);
  const filename = `${safeBaseName(state.meta.file)}-ocr.csv`;
  triggerBlobDownload(new Blob([content], { type: 'text/csv;charset=utf-8' }), filename);
  track('csv_download', { pages: state.pages.length, pro: true });
  track('text_export', { format: 'csv', pages: state.pages.length, pro: true });
  showToast(`Downloaded ${filename}`);
}

let searchablePdfBusy = false;
async function downloadSearchablePdf() {
  if (!state.meta || !state.pages.length || searchablePdfBusy) return;
  if (!requirePro('searchable_pdf')) return;
  searchablePdfBusy = true;
  const prevHtml = els.btnPdf ? els.btnPdf.innerHTML : '';
  if (els.btnPdf) { els.btnPdf.disabled = true; els.btnPdf.textContent = 'Building PDF…'; }
  try {
    const meta = state.meta;
    const { bytes, ocrPagesOverlaid } = await buildSearchablePdf({
      sourcePdfBytes: meta.kind === 'pdf' ? meta.sourcePdfBytes : null,
      pages: state.pages,
      title: `${safeBaseName(meta.file)} — TextOrbit OCR`,
      langs: meta.langs,
    });
    const filename = `${safeBaseName(meta.file)}-searchable.pdf`;
    triggerBlobDownload(new Blob([bytes], { type: 'application/pdf' }), filename);
    track('searchable_pdf_download', { pages: state.pages.length, ocr_pages: ocrPagesOverlaid, pro: true });
    showToast(`Downloaded ${filename} — text is now selectable and searchable`);
  } catch (err) {
    console.warn('[TextOrbit] searchable PDF failed:', err);
    showToast(err instanceof UserError ? err.message : 'Couldn’t build the searchable PDF. Try again.');
  } finally {
    searchablePdfBusy = false;
    if (els.btnPdf) {
      els.btnPdf.innerHTML = prevHtml;
      els.btnPdf.disabled = combinedText().trim().length === 0;
    }
  }
}

/* ---------- Pro license (Gumroad) ---------- */
function maskKey(key) {
  const k = String(key || '');
  if (k.length <= 8) return '••••';
  return `${k.slice(0, 4)}…${k.slice(-4)}`;
}

function readStoredLicense() {
  try {
    const raw = localStorage.getItem(PRO_STORAGE_KEY);
    if (!raw) return null;
    const d = JSON.parse(raw);
    if (d && typeof d.key === 'string' && d.key && d.productId === GUMROAD_PRODUCT_ID) return d;
  } catch { /* corrupt or blocked storage */ }
  return null;
}

function persistLicense() {
  try {
    localStorage.setItem(PRO_STORAGE_KEY, JSON.stringify({
      key: pro.key, productId: GUMROAD_PRODUCT_ID, email: pro.email || '',
      activatedAt: pro.activatedAt, checkedAt: pro.checkedAt,
    }));
  } catch { /* private mode — Pro stays active for this tab only */ }
}

async function verifyLicenseWithGumroad(key) {
  const body = new URLSearchParams();
  body.set('product_id', GUMROAD_PRODUCT_ID);
  body.set('license_key', key);
  body.set('increment_uses_count', 'false');
  const res = await fetch(GUMROAD_VERIFY_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: body.toString(),
  });
  let data = null;
  try { data = await res.json(); } catch { data = null; }
  return { status: res.status, data };
}

function licensePurchaseProblem(p) {
  if (!p) return null;
  if (p.refunded) return 'This license was refunded and is no longer active.';
  if (p.chargebacked) return 'This license was charged back and is no longer active.';
  if (p.disputed) return 'This license is under a payment dispute and is not active.';
  if (p.product_id && p.product_id !== GUMROAD_PRODUCT_ID) return 'This key belongs to a different product.';
  return null;
}

function setLicenseStatus(message, kind) {
  if (!els.licenseStatus) return;
  els.licenseStatus.textContent = message || '';
  els.licenseStatus.className = 'license-status' + (kind ? ' is-' + kind : '');
}

function setProPill(el, on) {
  if (!el) return;
  el.textContent = on ? 'Unlocked' : 'Pro';
  el.classList.toggle('is-unlocked', on);
}

function applyProState() {
  const on = !!pro.active;
  document.body.classList.toggle('pro-active', on);
  if (els.batchLocked) els.batchLocked.hidden = on;
  if (els.batchApp) els.batchApp.hidden = !on;
  setProPill(els.batchProPill, on);
  setProPill(els.pdfProPill, on);
  setProPill(els.jsonProPill, on);
  setProPill(els.csvProPill, on);
  setProPill(els.cleanupProPill, on);
  if (!on && els.layoutCleanup) els.layoutCleanup.checked = false;
  if (els.proState) els.proState.classList.toggle('is-active', on);
  if (els.proStateText) {
    els.proStateText.textContent = on
      ? `Pro is active on this browser (license ${maskKey(pro.key)}).`
      : 'Pro is not active on this browser yet.';
  }
  if (els.proActivateBtn) els.proActivateBtn.textContent = on ? 'Manage license' : 'Already bought? Activate license';
  if (els.modalActivate) els.modalActivate.hidden = on;
  if (els.modalActive) els.modalActive.hidden = !on;
  if (els.modalActiveKey) {
    els.modalActiveKey.textContent = on
      ? `License: ${maskKey(pro.key)}${pro.email ? ' · ' + pro.email : ''}${pro.activatedAt ? ' · activated ' + new Date(pro.activatedAt).toLocaleDateString() : ''}`
      : '';
  }
}

function requirePro(location) {
  if (pro.active) return true;
  openProModal(location);
  return false;
}

async function activateLicense(rawKey) {
  const key = String(rawKey || '').trim();
  if (!key) { setLicenseStatus('Paste your Gumroad license key first.', 'error'); return; }
  if (key.length < 8) { setLicenseStatus('That doesn’t look like a Gumroad license key. Paste the full key from your receipt.', 'error'); return; }
  setLicenseStatus('Verifying your license with Gumroad…', 'pending');
  if (els.btnActivate) els.btnActivate.disabled = true;
  try {
    const { data } = await verifyLicenseWithGumroad(key);
    if (data && data.success === true) {
      const p = data.purchase || {};
      const problem = licensePurchaseProblem(p);
      if (problem) {
        setLicenseStatus(problem, 'error');
        track('pro_activate', { result: 'inactive' });
        return;
      }
      const now = Date.now();
      pro = { active: true, key, email: p.email || '', activatedAt: now, checkedAt: now };
      persistLicense();
      applyProState();
      setLicenseStatus('Pro unlocked on this browser. Batch OCR, searchable PDF and JSON export are ready.', 'success');
      showToast('Pro unlocked on this browser.');
      track('pro_activate', { result: 'success' });
      if (els.licenseKeyInput) els.licenseKeyInput.value = '';
    } else {
      setLicenseStatus('That license key wasn’t recognized for TextOrbit Pro. Check for typos and paste the key from your Gumroad receipt.', 'error');
      track('pro_activate', { result: 'invalid' });
    }
  } catch {
    setLicenseStatus('Couldn’t reach Gumroad to verify the key. Check your connection and try again.', 'error');
    track('pro_activate', { result: 'error' });
  } finally {
    if (els.btnActivate) els.btnActivate.disabled = false;
  }
}

function deactivatePro(silent) {
  pro = { active: false, key: '', email: '', activatedAt: 0, checkedAt: 0 };
  try { localStorage.removeItem(PRO_STORAGE_KEY); } catch { /* ignore */ }
  applyProState();
  setLicenseStatus('', '');
  if (!silent) {
    showToast('Pro deactivated on this browser.');
    track('pro_deactivate', {});
  }
}

async function revalidateLicense() {
  if (!pro.active || revalidatedThisLoad) return;
  revalidatedThisLoad = true;
  try {
    const { data } = await verifyLicenseWithGumroad(pro.key);
    if (data && data.success === true) {
      const problem = licensePurchaseProblem(data.purchase || {});
      if (problem) { deactivatePro(true); showToast(problem); return; }
      pro.checkedAt = Date.now();
      persistLicense();
    } else if (data && data.success === false) {
      deactivatePro(true);
      showToast('This Pro license is no longer valid. Please check your Gumroad receipt.');
    }
  } catch { /* offline — keep the locally verified license */ }
}

function initPro() {
  const stored = readStoredLicense();
  if (stored) {
    pro = { active: true, key: stored.key, email: stored.email || '', activatedAt: stored.activatedAt || 0, checkedAt: stored.checkedAt || 0 };
  }
  applyProState();
  if (pro.active && Date.now() - (pro.checkedAt || 0) > PRO_RECHECK_MS) revalidateLicense();
}

function openProModal(source) {
  if (!els.proModal) return;
  if (source) track('pro_gate_click', { location: source });
  if (source) track('pro_cta_click', { location: source, cta: 'gate' });
  els.proModal.hidden = false;
  requestAnimationFrame(() => els.proModal.classList.add('open'));
  document.body.classList.add('modal-open');
  setLicenseStatus('', '');
  if (!pro.active) setTimeout(() => { try { els.licenseKeyInput?.focus(); } catch { /* noop */ } }, 60);
  applyProState();
}

function closeProModal() {
  if (!els.proModal) return;
  els.proModal.classList.remove('open');
  els.proModal.hidden = true;
  document.body.classList.remove('modal-open');
}

/* ---------- Batch OCR (Pro) ---------- */
function isBatchMode() {
  return !!(els.paneBatch && els.paneBatch.classList.contains('active'));
}

function switchMode(mode) {
  const isBatch = mode === 'batch';
  els.tabSingle?.classList.toggle('active', !isBatch);
  els.tabSingle?.setAttribute('aria-selected', String(!isBatch));
  els.tabBatch?.classList.toggle('active', isBatch);
  els.tabBatch?.setAttribute('aria-selected', String(isBatch));
  els.paneSingle?.classList.toggle('active', !isBatch);
  els.paneBatch?.classList.toggle('active', isBatch);
  if (isBatch && !pro.active) track('pro_gate_click', { location: 'batch_tab' });
}

function resetItemResult(it) {
  it.status = 'queued';
  it.progress = 0;
  it.pages = [];
  it.error = '';
  it.langs = null;
  it.sourcePdfBytes = null;
  it.thumb = null;
  it.elapsed = 0;
}

function addBatchFiles(fileList) {
  const files = Array.from(fileList || []);
  let added = 0;
  let rejected = 0;
  let tooBig = 0;
  let over = 0;
  for (const f of files) {
    if (batch.items.length >= BATCH_LIMIT) { over += 1; continue; }
    const kind = classifyFile(f);
    if (!kind) { rejected += 1; continue; }
    if (f.size > MAX_FILE_BYTES) { tooBig += 1; continue; }
    batch.items.push({
      id: ++batch.seq,
      file: f,
      name: f.name || 'file',
      kind,
      base: safeBaseName(f.name || 'file'),
      status: 'queued',
      progress: 0,
      pages: [],
      error: '',
      langs: null,
      sourcePdfBytes: null,
      thumb: null,
      elapsed: 0,
    });
    added += 1;
  }
  if (over) showToast(`A batch holds up to ${BATCH_LIMIT} files — ${over} extra file${over === 1 ? '' : 's'} were not added.`);
  else if (tooBig) showToast(`${tooBig} file${tooBig === 1 ? ' is' : 's are'} larger than 100 MB and were skipped.`);
  else if (rejected && !added) showToast('Unsupported file — choose PNG, JPG, WebP images or PDFs.');
  else if (rejected) showToast(`${rejected} unsupported file${rejected === 1 ? '' : 's'} skipped.`);
  else if (added) showToast(`Added ${added} file${added === 1 ? '' : 's'} to the batch`);
  renderBatchList();
  updateBatchUI();
}

function batchStatusLabel(it) {
  if (it.status === 'queued') return 'Queued';
  if (it.status === 'processing') return 'OCR…';
  if (it.status === 'done') return 'Done';
  if (it.status === 'error') return 'Error';
  return it.status;
}

function renderBatchList() {
  if (!els.batchList) return;
  els.batchList.innerHTML = '';
  batch.items.forEach((it) => {
    const li = document.createElement('li');
    li.className = 'batch-item';
    li.dataset.id = String(it.id);
    li.dataset.status = it.status;

    const thumb = document.createElement('div');
    thumb.className = `batch-thumb is-${it.kind}`;
    if (it.thumb) {
      const img = document.createElement('img');
      img.src = it.thumb;
      img.alt = '';
      thumb.append(img);
    } else {
      thumb.textContent = it.kind === 'pdf' ? 'PDF' : 'IMG';
    }

    const info = document.createElement('div');
    info.className = 'batch-info';
    const name = document.createElement('div');
    name.className = 'batch-name';
    name.textContent = it.name;
    const meta = document.createElement('div');
    meta.className = 'batch-meta';
    if (it.status === 'done') {
      const avg = averageConfidence(it.pages);
      meta.textContent = `${it.pages.length} page${it.pages.length === 1 ? '' : 's'} · ${langLabel(it.langs || [])}${avg != null ? ` · ${avg}% confidence` : ' · text layer'} · ${it.elapsed.toFixed(1)}s`;
    } else if (it.status === 'error') {
      meta.textContent = it.error || 'Failed';
    } else if (it.status === 'processing') {
      const c = batch.cur && batch.cur.item === it ? batch.cur : null;
      const pg = c && (c.pageTotal || 1) > 1 ? ` · page ${Math.min(c.pageTotal, c.pageIndex + 1)} of ${c.pageTotal}` : '';
      meta.textContent = `${it.kind === 'pdf' ? 'PDF' : 'Image'} · OCR running…${pg}`;
    } else {
      meta.textContent = it.kind === 'pdf' ? 'PDF · queued' : 'Image · queued';
    }
    info.append(name, meta);

    const actions = document.createElement('div');
    actions.className = 'batch-item-actions';
    const chip = document.createElement('span');
    chip.className = 'batch-chip';
    chip.dataset.chip = it.status;
    chip.textContent = batchStatusLabel(it);
    actions.append(chip);
    if (!batch.running) {
      const rm = document.createElement('button');
      rm.type = 'button';
      rm.className = 'btn btn-ghost btn-sm';
      rm.textContent = '×';
      rm.setAttribute('aria-label', `Remove ${it.name}`);
      rm.dataset.remove = String(it.id);
      actions.append(rm);
    }
    li.append(thumb, info, actions);
    els.batchList.append(li);
  });
}

function updateBatchUI() {
  const total = batch.items.length;
  const doneCount = batch.items.filter((it) => it.status === 'done').length;
  if (els.btnBatchStart) {
    els.btnBatchStart.disabled = batch.running || total === 0;
    els.btnBatchStart.textContent = batch.running ? 'OCR running…' : (total ? `Start OCR (${total})` : 'Start OCR');
  }
  if (els.btnBatchZip) {
    els.btnBatchZip.disabled = batch.running || batch.zipBusy || doneCount === 0;
    els.btnBatchZip.textContent = batch.zipBusy ? 'Building ZIP…' : (doneCount ? `Download ZIP (${doneCount})` : 'Download ZIP');
  }
  if (els.btnBatchClear) els.btnBatchClear.disabled = batch.running || total === 0;
  if (els.btnBatchCancel) els.btnBatchCancel.disabled = !batch.running;
}

function clearBatch() {
  if (batch.running) return;
  batch.items = [];
  if (els.batchProgress) els.batchProgress.hidden = true;
  renderBatchList();
  updateBatchUI();
}

function updateBatchProgress() {
  if (!els.batchProgress || !batch.items.length) return;
  const cur = batch.cur;
  let overall = 0;
  if (batch.phase === 'engine') {
    overall = Math.min(10, (batch.loadProgress || 0) * 10);
    els.batchProgressText.textContent = batch.engineLabel || 'Loading OCR engine & language pack…';
  } else if (cur) {
    const frac = (cur.pageIndex + Math.min(1, Math.max(0, cur.pageProgress || 0))) / Math.max(1, cur.pageTotal || 1);
    overall = ((cur.index + Math.min(1, Math.max(0, frac))) / batch.items.length) * 100;
    const pg = (cur.pageTotal || 1) > 1 ? ` · page ${Math.min(cur.pageTotal, cur.pageIndex + 1)} of ${cur.pageTotal}` : '';
    els.batchProgressText.textContent = `OCR ${cur.index + 1}/${batch.items.length} · ${cur.name}${pg}${cur.label ? ' — ' + cur.label : ''}`;
  }
  els.batchFillBar.style.width = `${Math.max(0, Math.min(100, overall)).toFixed(1)}%`;
  const row = cur && cur.item && els.batchList ? els.batchList.querySelector(`[data-id="${cur.item.id}"]`) : null;
  const meta = row ? row.querySelector('.batch-meta') : null;
  if (meta && cur.item.status === 'processing') {
    const pg = (cur.pageTotal || 1) > 1 ? ` · page ${Math.min(cur.pageTotal, cur.pageIndex + 1)} of ${cur.pageTotal}` : '';
    meta.textContent = `${cur.item.kind === 'pdf' ? 'PDF' : 'Image'} · OCR running…${pg}`;
  }
}

function batchWorkerLog(m) {
  if (!batch.running) return;
  const p = typeof m.progress === 'number' ? Math.max(0, Math.min(1, m.progress)) : 0;
  switch (m.status) {
    case 'loading tesseract core':
      batch.phase = 'engine'; batch.loadProgress = p * 0.18; batch.engineLabel = `Loading OCR engine… ${Math.round(p * 100)}%`;
      updateBatchProgress(); break;
    case 'initializing tesseract':
      batch.phase = 'engine'; batch.loadProgress = 0.2; batch.engineLabel = 'Starting the OCR engine…'; updateBatchProgress(); break;
    case 'loading language traineddata':
      batch.phase = 'engine'; batch.loadProgress = 0.22 + p * 0.73; batch.engineLabel = `Loading ${langLabel(getLangs())} language pack… ${Math.round(p * 100)}%`;
      updateBatchProgress(); break;
    case 'initializing api':
      batch.phase = 'engine'; batch.loadProgress = 0.97; batch.engineLabel = 'Preparing the recognizer…'; updateBatchProgress(); break;
    case 'recognizing text':
      batch.phase = 'ocr';
      if (batch.cur) { batch.cur.pageProgress = p; batch.cur.label = `${Math.round(p * 100)}%`; }
      updateBatchProgress(); break;
    default: break;
  }
}

async function startBatch() {
  if (batch.running || !batch.items.length) return;
  if (!requirePro('batch_start')) return;
  const items = batch.items;
  const langs = getLangs();
  const langKey = langs.join('+');
  batch.running = true;
  batch.cancelRequested = false;
  batch.zipBusy = false;
  batch.runId += 1;
  const runId = batch.runId;
  batch.cur = null;
  batch.phase = 'engine';
  batch.loadProgress = 0;
  items.forEach((it) => { resetItemResult(it); it.langs = langs.slice(); });
  state.workerLogger = batchWorkerLog;
  els.batchProgress.hidden = false;
  els.batchFillBar.style.width = '0%';
  els.batchProgressText.textContent = 'Preparing…';
  renderBatchList();
  updateBatchUI();

  const t0 = performance.now();
  let ok = 0;
  let failed = 0;
  let totalPages = 0;
  track('batch_start', { file_count: items.length, lang: langKey, pro: true });

  try {
    const worker = await ensureWorkerCore(langs, () => batch.cancelRequested || batch.runId !== runId, {
      onCached: () => { batch.phase = 'ocr'; updateBatchProgress(); },
      onLoadStart: () => { batch.phase = 'engine'; batch.loadProgress = 0; batch.engineLabel = `Loading OCR engine & ${langLabel(langs)} language pack…`; updateBatchProgress(); },
      onLoaded: () => { batch.phase = 'ocr'; },
    });
    if (batch.cancelRequested || batch.runId !== runId) throw new CancelledError();
    try { await worker.setParameters({ tessedit_pageseg_mode: getLayoutMode() }); } catch (e) { /* ignore */ }

    for (let i = 0; i < items.length; i += 1) {
      if (batch.cancelRequested || batch.runId !== runId) break;
      const it = items[i];
      it.status = 'processing';
      batch.cur = { index: i, item: it, name: it.name, pageIndex: 0, pageTotal: 1, pageProgress: 0, label: '' };
      batch.phase = 'ocr';
      renderBatchList();
      updateBatchProgress();
      const itemStart = performance.now();
      try {
        const hooks = {
          onThumb: (thumb) => { it.thumb = thumb; },
          onFirstPdfThumb: (thumb) => { if (!it.thumb) it.thumb = thumb; },
          onPagesKnown: (total) => { if (batch.cur && batch.cur.item === it) { batch.cur.pageTotal = total; updateBatchProgress(); } },
          onPageStart: (pageIdx, total) => { if (batch.cur && batch.cur.item === it) { batch.cur.pageIndex = pageIdx; batch.cur.pageTotal = total; batch.cur.pageProgress = 0; batch.cur.label = ''; updateBatchProgress(); } },
          onPageEmbedded: () => { if (batch.cur && batch.cur.item === it) { batch.cur.pageProgress = 1; batch.cur.label = 'text layer'; updateBatchProgress(); } },
          onPageRenderStart: () => { if (batch.cur && batch.cur.item === it) { batch.cur.pageProgress = 0; batch.cur.label = ''; updateBatchProgress(); } },
        };
        const res = await ocrFile(it.file, it.kind, {
          worker, langs,
          isCancelled: () => batch.cancelRequested || batch.runId !== runId,
          hooks,
        });
        it.pages = res.pages;
        it.sourcePdfBytes = res.sourcePdfBytes;
        it.elapsed = (performance.now() - itemStart) / 1000;
        it.status = 'done';
        it.progress = 1;
        ok += 1;
        totalPages += res.pages.length;
      } catch (err) {
        if (err instanceof CancelledError || batch.cancelRequested || batch.runId !== runId) { it.status = 'queued'; break; }
        console.warn('[TextOrbit] batch item failed:', it.name, err);
        it.status = 'error';
        it.error = err instanceof UserError ? err.message : 'Couldn’t read this file.';
        failed += 1;
      }
      renderBatchList();
      updateBatchProgress();
    }

    if (batch.cancelRequested || batch.runId !== runId) {
      items.forEach((it) => { if (it.status === 'processing') it.status = 'queued'; });
      showToast('Batch cancelled');
    } else {
      const secs = (performance.now() - t0) / 1000;
      track('batch_complete', { file_count: items.length, ok, failed, pages: totalPages, seconds: Number(secs.toFixed(1)), pro: true });
      showToast(failed === 0
        ? `Batch complete — ${ok} file${ok === 1 ? '' : 's'} ready. Download the ZIP.`
        : `Batch finished: ${ok} done, ${failed} failed.`);
    }
  } catch (err) {
    if (err instanceof CancelledError) {
      showToast('Batch cancelled');
    } else {
      console.warn('[TextOrbit] batch failed:', err);
      showToast(err instanceof UserError ? err.message : 'Batch failed. Check the list and try again.');
      items.forEach((it) => { if (it.status === 'processing') { it.status = 'error'; it.error = 'Batch stopped'; } });
    }
  } finally {
    batch.running = false;
    batch.cur = null;
    state.workerLogger = handleWorkerLog;
    renderBatchList();
    updateBatchUI();
  }
}

function cancelBatch() {
  if (!batch.running) return;
  batch.cancelRequested = true;
  batch.runId += 1;
  if (els.btnBatchCancel) els.btnBatchCancel.disabled = true;
  if (els.batchProgressText) els.batchProgressText.textContent = 'Cancelling…';
  const w = state.worker;
  state.worker = null;
  state.workerLangs = null;
  if (w) { try { w.terminate(); } catch (e) { /* ignore */ } }
}

function buildBatchIndexMarkdown(manifest) {
  const lines = [
    '# TextOrbit batch export', '',
    `_Exported ${manifest.exportedAt} · ${manifest.files.length} file${manifest.files.length === 1 ? '' : 's'} · 100% in the browser_`, '',
    '| File | Pages | Words | Average confidence | Outputs |',
    '| --- | --- | --- | --- | --- |',
  ];
  manifest.files.forEach((f) => {
    lines.push(`| ${f.file} | ${f.pages} | ${f.words} | ${f.averageConfidence == null ? 'text layer' : f.averageConfidence + '%'} | ${f.outputs.join(', ')} |`);
  });
  lines.push('', '## Files', '');
  manifest.files.forEach((f) => {
    lines.push(
      `### ${f.file}`, '',
      `- Kind: ${f.kind}`,
      `- Pages: ${f.pages}`,
      `- Words: ${f.words}`,
      `- Average confidence: ${f.averageConfidence == null ? 'text layer (no OCR needed)' : f.averageConfidence + '%'}`,
      `- Outputs: ${f.outputs.join(', ')}`, ''
    );
  });
  return lines.join('\n') + '\n';
}

async function downloadBatchZip() {
  if (batch.running || batch.zipBusy) return;
  const doneItems = batch.items.filter((it) => it.status === 'done' && it.pages && it.pages.length);
  if (!doneItems.length) return;
  if (!requirePro('zip_download')) return;
  batch.zipBusy = true;
  updateBatchUI();
  els.batchProgress.hidden = false;
  els.batchFillBar.style.width = '0%';
  try {
    const includePdf = !!(els.batchIncludePdf && els.batchIncludePdf.checked);
    const encoder = new TextEncoder();
    const entries = [];
    const used = new Map();
    const manifest = {
      app: 'TextOrbit', version: APP_VERSION, export: 'batch',
      exportedAt: new Date().toISOString(), includeSearchablePdf: includePdf, files: [],
    };
    for (let i = 0; i < doneItems.length; i += 1) {
      const it = doneItems[i];
      let base = it.base || 'file';
      const n = (used.get(base) || 0) + 1;
      used.set(base, n);
      if (n > 1) base = `${base}-${n}`;
      els.batchProgressText.textContent = `Building ZIP… ${i + 1}/${doneItems.length} · ${it.name}`;
      els.batchFillBar.style.width = `${((i / doneItems.length) * 100).toFixed(1)}%`;
      const langs = it.langs || [];
      const avg = averageConfidence(it.pages);
      const textOut = combinePagesText(it.pages);
      const outputs = [`${base}.txt`, `${base}.md`, `${base}.json`, `${base}.csv`];
      entries.push({ name: `${base}.txt`, data: encoder.encode(textOut + '\n') });
      entries.push({ name: `${base}.md`, data: encoder.encode(buildMarkdownFor(it.pages, { file: it.name, langs })) });
      entries.push({ name: `${base}.json`, data: encoder.encode(buildJsonFor(it.pages, { file: it.name, kind: it.kind, langs }, avg)) });
      entries.push({ name: `${base}.csv`, data: encoder.encode(buildCsvFor(it.pages, { file: it.name, kind: it.kind, langs }, avg)) });
      let pdfState = includePdf ? 'error' : 'not_requested';
      if (includePdf) {
        try {
          const { bytes, ocrPagesOverlaid } = await buildSearchablePdf({
            sourcePdfBytes: it.kind === 'pdf' ? it.sourcePdfBytes : null,
            pages: it.pages,
            title: `${it.name} — TextOrbit OCR`,
            langs,
          });
          if (ocrPagesOverlaid > 0 || it.kind === 'pdf') {
            entries.push({ name: `${base}-searchable.pdf`, data: bytes });
            outputs.push(`${base}-searchable.pdf`);
            pdfState = 'included';
          } else {
            pdfState = 'no_ocr_pages';
          }
        } catch (err) {
          console.warn('[TextOrbit] batch searchable PDF failed for', it.name, err);
          pdfState = 'error';
        }
      }
      manifest.files.push({
        file: it.name, kind: it.kind, pages: it.pages.length,
        words: countWords(textOut), characters: textOut.length,
        averageConfidence: avg, searchablePdf: pdfState, outputs,
      });
      await new Promise((r) => setTimeout(r, 0));
    }
    els.batchProgressText.textContent = 'Writing ZIP…';
    entries.unshift({ name: 'manifest.json', data: encoder.encode(JSON.stringify(manifest, null, 2)) });
    entries.unshift({ name: 'index.md', data: encoder.encode(buildBatchIndexMarkdown(manifest)) });
    const zipBytes = await buildZip(entries);
    const filename = 'textorbit-batch.zip';
    triggerBlobDownload(new Blob([zipBytes], { type: 'application/zip' }), filename);
    els.batchFillBar.style.width = '100%';
    track('zip_download', { file_count: doneItems.length, entries: entries.length, bytes: zipBytes.length, include_pdf: includePdf, pro: true });
    showToast(`Saved ${filename} — ${doneItems.length} file${doneItems.length === 1 ? '' : 's'}`);
  } catch (err) {
    console.warn('[TextOrbit] ZIP failed:', err);
    showToast('Couldn’t build the ZIP. Try again with fewer files.');
  } finally {
    batch.zipBusy = false;
    els.batchProgress.hidden = true;
    updateBatchUI();
  }
}

/* ---------- Local ZIP writer (Store/Deflate, no dependencies) ---------- */
let CRC_TABLE = null;
function crcTable() {
  if (CRC_TABLE) return CRC_TABLE;
  const table = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
    table[n] = c >>> 0;
  }
  CRC_TABLE = table;
  return table;
}
function crc32(bytes) {
  const table = crcTable();
  let crc = 0xFFFFFFFF;
  for (let i = 0; i < bytes.length; i++) crc = (crc >>> 8) ^ table[(crc ^ bytes[i]) & 0xFF];
  return (crc ^ 0xFFFFFFFF) >>> 0;
}
function dosDateTime(d) {
  const time = ((d.getHours() & 31) << 11) | ((d.getMinutes() & 63) << 5) | ((Math.floor(d.getSeconds() / 2)) & 31);
  const date = (((d.getFullYear() - 1980) & 127) << 9) | (((d.getMonth() + 1) & 15) << 5) | (d.getDate() & 31);
  return { time, date };
}
async function deflateRaw(bytes) {
  if (typeof CompressionStream === 'undefined' || typeof Response === 'undefined') return null;
  try {
    const stream = new Blob([bytes]).stream().pipeThrough(new CompressionStream('deflate-raw'));
    return new Uint8Array(await new Response(stream).arrayBuffer());
  } catch { return null; }
}
async function buildZip(entries, onProgress) {
  const encoder = new TextEncoder();
  const stamp = dosDateTime(new Date());
  const parts = [];
  const central = [];
  let offset = 0;
  for (let i = 0; i < entries.length; i++) {
    const nameBytes = encoder.encode(entries[i].name);
    const raw = entries[i].data;
    const crc = crc32(raw);
    let method = 0;
    let payload = raw;
    if (raw.length > 512) {
      const deflated = await deflateRaw(raw);
      if (deflated && deflated.length < raw.length) { method = 8; payload = deflated; }
    }
    const local = new Uint8Array(30 + nameBytes.length);
    const lv = new DataView(local.buffer);
    lv.setUint32(0, 0x04034b50, true);
    lv.setUint16(4, 20, true);
    lv.setUint16(6, 0x0800, true);
    lv.setUint16(8, method, true);
    lv.setUint16(10, stamp.time, true);
    lv.setUint16(12, stamp.date, true);
    lv.setUint32(14, crc, true);
    lv.setUint32(18, payload.length, true);
    lv.setUint32(22, raw.length, true);
    lv.setUint16(26, nameBytes.length, true);
    lv.setUint16(28, 0, true);
    local.set(nameBytes, 30);
    parts.push(local, payload);

    const cd = new Uint8Array(46 + nameBytes.length);
    const cv = new DataView(cd.buffer);
    cv.setUint32(0, 0x02014b50, true);
    cv.setUint16(4, 20, true);
    cv.setUint16(6, 20, true);
    cv.setUint16(8, 0x0800, true);
    cv.setUint16(10, method, true);
    cv.setUint16(12, stamp.time, true);
    cv.setUint16(14, stamp.date, true);
    cv.setUint32(16, crc, true);
    cv.setUint32(20, payload.length, true);
    cv.setUint32(24, raw.length, true);
    cv.setUint16(28, nameBytes.length, true);
    cv.setUint16(30, 0, true);
    cv.setUint16(32, 0, true);
    cv.setUint16(34, 0, true);
    cv.setUint16(36, 0, true);
    cv.setUint32(38, 0, true);
    cv.setUint32(42, offset, true);
    cd.set(nameBytes, 46);
    central.push(cd);
    offset += local.length + payload.length;
    if (typeof onProgress === 'function') onProgress(i + 1, entries.length);
  }
  let centralSize = 0;
  for (let j = 0; j < central.length; j++) centralSize += central[j].length;
  const eocd = new Uint8Array(22);
  const ev = new DataView(eocd.buffer);
  ev.setUint32(0, 0x06054b50, true);
  ev.setUint16(4, 0, true);
  ev.setUint16(6, 0, true);
  ev.setUint16(8, entries.length, true);
  ev.setUint16(10, entries.length, true);
  ev.setUint32(12, centralSize, true);
  ev.setUint32(16, offset, true);
  ev.setUint16(20, 0, true);
  const total = offset + centralSize + eocd.length;
  const out = new Uint8Array(total);
  let pos = 0;
  for (let p = 0; p < parts.length; p++) { out.set(parts[p], pos); pos += parts[p].length; }
  for (let q = 0; q < central.length; q++) { out.set(central[q], pos); pos += central[q].length; }
  out.set(eocd, pos);
  return out;
}
