// Same-origin PDF.js evidence viewer. Worker and engine come from one pinned bundle.
import * as pdfjsLib from "/assets/vendor/pdfjs/pdf.mjs";

const PDFJS_ROOT = "/assets/vendor/pdfjs/";
pdfjsLib.GlobalWorkerOptions.workerSrc = PDFJS_ROOT + "pdf.worker.mjs";

const viewer = document.getElementById("pdf-viewer");
const canvas = document.getElementById("pdf-canvas");
const statusEl = document.getElementById("pdf-status");
const textEl = document.getElementById("pdf-text");
const pageInput = document.getElementById("pdf-page");
const pageCount = document.getElementById("pdf-page-count");
const previousButton = document.getElementById("pdf-prev");
const nextButton = document.getElementById("pdf-next");

const state = { ready: false, page: 1, numPages: 0 };
let documentTask = null;
let renderTask = null;
let navigationToken = 0;

window.__HYDROINDEX_PDF__ = {
  getState: () => ({ ...state, status: statusEl.textContent }),
};

function pageFromHash() {
  const params = new URLSearchParams(window.location.hash.replace(/^#/, ""));
  const requested = Number.parseInt(params.get("page") || "", 10);
  return Number.isFinite(requested) && requested > 0 ? requested : 1;
}

function setStatus(message) {
  statusEl.textContent = message;
}

async function goToPage(requested, { updateHash = true } = {}) {
  if (!state.numPages) return;
  const target = Math.min(Math.max(requested, 1), state.numPages);
  const token = ++navigationToken;
  state.page = target;
  pageInput.value = String(target);
  canvas.setAttribute("aria-label", `Sayfa ${target} görüntüsü`);
  setStatus(`Sayfa ${target} / ${state.numPages}`);
  if (updateHash) {
    window.history.replaceState(null, "", `#page=${target}`);
  }

  const pdfPage = await documentTask.getPage(target);
  if (token !== navigationToken) return;

  const unscaled = pdfPage.getViewport({ scale: 1 });
  const available = Math.max(320, (viewer.clientWidth || 800) - 32);
  const scale = Math.min(2, available / unscaled.width);
  const viewport = pdfPage.getViewport({ scale });
  const outputScale = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = Math.floor(viewport.width * outputScale);
  canvas.height = Math.floor(viewport.height * outputScale);
  canvas.style.width = `${Math.floor(viewport.width)}px`;
  canvas.style.height = `${Math.floor(viewport.height)}px`;

  if (renderTask) {
    renderTask.cancel();
    renderTask = null;
  }
  renderTask = pdfPage.render({
    canvasContext: canvas.getContext("2d"),
    viewport,
    transform: outputScale === 1 ? null : [outputScale, 0, 0, outputScale, 0, 0],
  });
  try {
    await renderTask.promise;
  } catch (error) {
    if (error && error.name === "RenderingCancelledException") return;
    throw error;
  } finally {
    renderTask = null;
  }
  if (token !== navigationToken) return;

  const content = await pdfPage.getTextContent();
  if (token !== navigationToken) return;
  const text = content.items
    .map((item) => item.str)
    .join(" ")
    .replace(/\s+/g, " ")
    .trim();
  textEl.textContent = text
    ? `Sayfa ${target}. ${text}`
    : `Sayfa ${target}. Bu sayfada seçilebilir metin yok; sayfa görüntü olarak gösteriliyor.`;
}

function step(delta) {
  goToPage(state.page + delta).catch(reportFailure);
}

function reportFailure() {
  setStatus("PDF görüntülenemedi. PDF dosyasını indirerek açabilirsiniz.");
}

previousButton.addEventListener("click", () => step(-1));
nextButton.addEventListener("click", () => step(1));
pageInput.addEventListener("change", () => {
  const requested = Number.parseInt(pageInput.value, 10);
  goToPage(Number.isFinite(requested) ? requested : state.page).catch(reportFailure);
});

window.addEventListener("hashchange", () => {
  goToPage(pageFromHash(), { updateHash: false }).catch(reportFailure);
});

document.addEventListener("keydown", (event) => {
  if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey) return;
  if (["INPUT", "TEXTAREA", "SELECT", "BUTTON"].includes(event.target.tagName)) return;
  if (event.key === "ArrowLeft" || event.key === "PageUp") {
    event.preventDefault();
    step(-1);
  } else if (event.key === "ArrowRight" || event.key === "PageDown") {
    event.preventDefault();
    step(1);
  } else if (event.key === "Home") {
    event.preventDefault();
    goToPage(1).catch(reportFailure);
  } else if (event.key === "End") {
    event.preventDefault();
    goToPage(state.numPages).catch(reportFailure);
  }
});

async function boot() {
  try {
    documentTask = await pdfjsLib.getDocument({
      url: viewer.dataset.pdfUrl,
      cMapUrl: PDFJS_ROOT + "cmaps/",
      cMapPacked: true,
      standardFontDataUrl: PDFJS_ROOT + "standard_fonts/",
      wasmUrl: PDFJS_ROOT + "wasm/",
    }).promise;
  } catch (error) {
    console.error(error);
    reportFailure();
    return;
  }
  state.numPages = documentTask.numPages;
  state.ready = true;
  pageCount.textContent = `/ ${state.numPages}`;
  pageInput.max = String(state.numPages);
  nextButton.disabled = state.numPages < 2;
  previousButton.disabled = state.numPages < 2;
  await goToPage(pageFromHash(), { updateHash: false });
}

boot().catch(reportFailure);
