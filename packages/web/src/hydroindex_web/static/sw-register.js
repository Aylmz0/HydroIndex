// Register the shell-only service worker; PDFs and PDF.js assets stay network-only.
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}
