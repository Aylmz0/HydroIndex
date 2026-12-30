// Mark the current section in the masthead navigation (teal underline).
(function () {
  var path = window.location.pathname;
  var section =
    path === "/"
      ? "/"
      : path.startsWith("/sular")
        ? "/sular"
        : path.startsWith("/harita")
          ? "/harita"
          : path.startsWith("/kartlar")
            ? "/kartlar"
            : path.startsWith("/sozluk")
              ? "/sozluk"
              : path.startsWith("/senaryolar")
                ? "/senaryolar"
                : path.startsWith("/yontem")
                  ? "/yontem"
                  : null;
  if (!section) return;
  document.querySelectorAll(".nav-link").forEach(function (link) {
    if (link.getAttribute("href") === section) {
      link.classList.add("is-active");
      link.setAttribute("aria-current", "page");
    }
  });
})();
