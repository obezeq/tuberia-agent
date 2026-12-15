/* The few things HTML alone cannot do here. This text never changes and nothing is added to it, so no word
   from a model or from the library can become code. Without it the page still works. */
(() => {
  if (window.tuberiaPage) return;
  window.tuberiaPage = true;

  // A live region has to stay in place while its text changes. Streamlit replaces whole blocks.
  const live = document.createElement("div");
  live.className = "tr-sr";
  live.setAttribute("role", "status");
  live.setAttribute("aria-live", "polite");
  document.body.append(live);

  let said = "", focused = null, clock = null, start = 0;

  const look = () => {
    const text = document.querySelector("[data-tr-say]")?.textContent.trim() ?? "";
    if (text !== said) live.textContent = said = text;

    const heading = document.querySelector("[data-tr-focus]");
    const view = heading?.dataset.trFocus;
    if (heading && view !== focused) {
      const first = focused === null;
      focused = view;
      if (!first) {
        if (!heading.dataset.trStay) document.querySelector('[data-testid="stMain"]')?.scrollTo(0, 0);
        heading.focus({ preventScroll: true });
      }
    }

    const timer = document.querySelector("[data-tr-clock]");
    if (timer && timer !== clock) start = performance.now() - Number(timer.dataset.trClock) * 1000;
    clock = timer;
  };

  // A link to a place in the page moves there without changing the address. On Streamlit Community Cloud a new
  // address is copied to the page around the app, which then loses the visitor's session and their key.
  document.addEventListener(
    "click",
    (event) => {
      const link = event.target instanceof Element ? event.target.closest('a[href^="#"]') : null;
      if (!link || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      let place = null;
      try {
        place = document.getElementById(decodeURIComponent(link.getAttribute("href").slice(1)));
      } catch {
        return;
      }
      if (!place) return;
      event.preventDefault();
      const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
      place.scrollIntoView({ behavior: still ? "auto" : "smooth", block: "start" });
      if (!place.hasAttribute("tabindex")) place.setAttribute("tabindex", "-1");
      place.focus({ preventScroll: true });
      document.querySelectorAll(".tr-here").forEach((old) => old.classList.remove("tr-here"));
      place.classList.add("tr-here");
    },
    true,
  );

  new MutationObserver(look).observe(document.body, { childList: true, subtree: true, characterData: true });
  look();
  setInterval(() => {
    if (!clock) return;
    const seconds = Math.floor((performance.now() - start) / 1000);
    clock.textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  }, 1000);
})();
