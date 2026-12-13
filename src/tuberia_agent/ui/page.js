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

  new MutationObserver(look).observe(document.body, { childList: true, subtree: true, characterData: true });
  look();
  setInterval(() => {
    if (!clock) return;
    const seconds = Math.floor((performance.now() - start) / 1000);
    clock.textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  }, 1000);
})();
