// On every page: once the app has been updated, the page opens again by itself, where it was, as soon as nothing on
// it would be lost. Until then a small note says so. A page can say more about itself:
//   window.hasWorkInHand()  true while a choice is half made or a save failed
//   window.canUndo()        true while there is something to undo, which opening it again forgets
//   window.placeNow()       what its address needs to come back to the same place, as { name: value or null }
//   window.savesUnderWay()  resolves once the saves on their way have been answered
//   window.playsByItself    its video plays without anyone watching
(() => {
  const CHECK_MS = 15000;
  const UNUSED_MS = 180000;  // someone may be looking at a page they are not touching
  const UNUSED_HIDDEN_MS = 60000;
  const UNUSED_WITH_UNDO_MS = 1800000;  // long enough that nobody is coming back to undo what they just did
  const pageVersion = document.documentElement.dataset.version;
  const pageVideo = document.documentElement.dataset.video;
  let lastUsed = Date.now();
  const TEXT_BOX = "input:not([type]), input[type=text], input[type=search], input[type=url], input[type=number], textarea";
  let typedIn = null;  // a box not left since: leaving one saves what it says, or drops it
  let isChecking = false;

  for (const type of ["pointerdown", "pointermove", "keydown", "wheel"]) {
    document.addEventListener(type, () => { lastUsed = Date.now(); }, { capture: true, passive: true });
  }
  document.addEventListener("input", (event) => {
    lastUsed = Date.now();
    if (event.target.matches(TEXT_BOX)) typedIn = event.target;
  }, { capture: true });
  document.addEventListener("focusout", () => { if (document.hasFocus()) typedIn = null; }, { capture: true });

  const note = document.createElement("div");
  note.setAttribute("role", "status");
  note.hidden = true;
  note.style.cssText = "position: fixed; right: 12px; bottom: calc(12px + var(--dockHeight, 0px)); z-index: 50; padding: 6px 8px 6px 12px; border-radius: 6px;"
    + " background: #2a2f38; border: 1px solid #5a5f67; color: #e8e8e8; font: 13px system-ui, sans-serif;";
  const reload = Object.assign(document.createElement("button"), { textContent: "Reload" });
  reload.style.cssText = "margin-left: 10px; padding: 4px 10px; border-radius: 6px; border: 1px solid #5a5f67; background: #1e222a;"
    + " color: #e8e8e8; font: inherit; cursor: pointer;";
  reload.addEventListener("click", async () => {
    await savesAnswered();
    if (!hasWorkInHand() || confirm("Something on this page isn't finished or saved. Reload anyway?")) openAgain();
  });
  note.append("The app was updated.", reload);

  function savesAnswered() {
    return window.savesUnderWay ? window.savesUnderWay() : Promise.resolve();
  }

  function wouldAskBeforeLeaving() {
    // The page's own check for unsaved work, the one that asks before the tab is closed.
    return !window.dispatchEvent(new Event("beforeunload", { cancelable: true }));
  }

  function hasWorkInHand() {
    return Boolean(window.hasWorkInHand && window.hasWorkInHand());
  }

  function isWatching() {
    return !window.playsByItself && [...document.querySelectorAll("video")].some((video) => !video.paused);
  }

  function isInUse() {
    const unusedFor = Date.now() - lastUsed;
    const longEnough = document.hidden ? UNUSED_HIDDEN_MS : UNUSED_MS;
    return unusedFor < (window.canUndo && window.canUndo() ? UNUSED_WITH_UNDO_MS : longEnough)
      || (typedIn !== null && typedIn === document.activeElement)
      || document.querySelector("dialog:modal, :popover-open:not(#snackbar)") !== null
      || isWatching()
      || hasWorkInHand()
      || wouldAskBeforeLeaving();
  }

  function openAgain() {
    const address = new URL(window.location.href);
    for (const [name, value] of Object.entries(window.placeNow ? window.placeNow() : {})) {
      if (value === null) address.searchParams.delete(name); else address.searchParams.set(name, value);
    }
    history.replaceState(null, "", address);
    window.location.reload();
  }

  async function check() {
    if (isChecking) return;
    isChecking = true;
    try {
      await savesAnswered();
      const response = await fetch("/api/version").catch(() => null);
      const running = response && response.ok ? await response.json().catch(() => null) : null;
      if (!running) return;
      // With another video open since, opening this page again would take the app away from that one.
      const isOtherVideoOpen = Boolean(pageVideo) && running.video !== pageVideo;
      const isOutOfDate = running.version !== pageVersion && !isOtherVideoOpen;
      note.hidden = !isOutOfDate;
      if (isOutOfDate && !isInUse()) openAgain();
    } finally {
      isChecking = false;
    }
  }

  document.body.append(note);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) check(); });
  setInterval(check, CHECK_MS);
})();
