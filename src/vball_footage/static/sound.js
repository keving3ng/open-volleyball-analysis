// The volume control on every video: a speaker to mute and a slider, the same one everywhere, kept between pages.
// A page puts <div class="volumeBox" data-for="ID OF THE VIDEO" data-key="MUTE KEY"></div> beside its video, starts the
// video muted, and calls window.toggleMute() for its mute key.
(() => {
  const KEPT_AS = "volume";
  const FIRST_LEVEL = 0.5;
  const QUIET_LEVEL = 0.5;  // below this the speaker shows one wave
  const SLOWEST_HEARD = 1;  // sound stretched out in slow motion is irritating
  const FASTEST_HEARD = 2;  // faster than this is only noise
  const SLIDER_KEYS = ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End", "PageUp", "PageDown"];
  const GESTURES = ["pointerup", "keydown", "click"];
  const boxes = [...document.querySelectorAll(".volumeBox")].map((box) => ({ box, video: document.getElementById(box.dataset.for) }));
  let isAllowed = navigator.userActivation.hasBeenActive;  // until a click or key, a video with sound may be stopped from playing
  let kept = readKept();
  let withSound = null;  // the addresses of videos that have any, once known

  const style = document.createElement("style");
  style.textContent = `
    .volumeBox { position: absolute; right: 8px; bottom: 8px; z-index: 2; display: flex; align-items: center; height: 32px; border-radius: 6px;
      background: rgba(0, 0, 0, 0.6); color: #fff; font: 13px system-ui, sans-serif; }
    .volumeBox button { display: flex; align-items: center; gap: 5px; height: 100%; margin: 0; padding: 0 8px; border: 0; background: none; color: inherit; font: inherit; cursor: pointer; }
    .volumeBox button:disabled { cursor: default; opacity: 0.7; }
    .volumeBox svg { width: 20px; height: 20px; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
    .volumeBox input { width: 0; margin: 0; opacity: 0; accent-color: #fff; cursor: pointer; transition: width 0.12s, opacity 0.12s, margin 0.12s; }
    .volumeBox:is(:hover, :focus-within, .held) input { width: 90px; margin-right: 10px; opacity: 1; }
    .player.courtMode .volumeBox { display: none; }`;
  document.head.append(style);

  function readKept() {
    const [level, muted] = (localStorage.getItem(KEPT_AS) || "").split(" ");
    const isLevel = level !== "" && Number(level) >= 0 && Number(level) <= 1;
    return { level: isLevel ? Number(level) : FIRST_LEVEL, isMuted: muted === "muted" };
  }

  function keep(level, isMuted) {
    kept = { level, isMuted };
    localStorage.setItem(KEPT_AS, `${level} ${isMuted ? "muted" : "on"}`);
    draw();
  }

  function silentSpeed(video) {
    if (video.playbackRate < SLOWEST_HEARD) return "Slow";
    return video.playbackRate > FASTEST_HEARD ? "Fast" : null;
  }

  function isQuiet(video) {
    const isUnwatched = document.hidden && Boolean(window.playsByItself);
    return !isAllowed || kept.isMuted || isUnwatched || silentSpeed(video) !== null;
  }

  function apply() {
    for (const { video } of boxes) {
      video.volume = kept.level;
      video.muted = isQuiet(video);
    }
  }

  function speaker(level) {
    const waves = level === 0 ? "M16 9l6 6M22 9l-6 6" : level < QUIET_LEVEL ? "M16 9a4 4 0 0 1 0 6" : "M16 9a4 4 0 0 1 0 6M19 6a8 8 0 0 1 0 12";
    return `<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M3 9v6h4l5 4V5L7 9z"/><path d="${waves}"/></svg>`;
  }

  function draw() {
    const level = kept.isMuted ? 0 : kept.level;
    const action = level === 0 ? "Turn the sound on" : "Mute";
    for (const { box, video } of boxes) {
      const speed = level === 0 ? null : silentSpeed(video);  // silent only for now: the sound is back at normal speed
      const [button, slider] = box.children;
      const isSilent = withSound !== null && video.currentSrc !== "" && !withSound.includes(new URL(video.currentSrc).pathname);
      button.disabled = isSilent;
      slider.hidden = isSilent;
      if (isSilent) {
        button.textContent = button.title = "No sound in this video";
        button.setAttribute("aria-label", button.title);
        continue;
      }
      button.innerHTML = `${speaker(speed ? 0 : level)}${speed ? `<span>${speed}</span>` : ""}<kbd>${box.dataset.key}</kbd>`;
      button.title = `${speed ? `Silent at this speed; the sound is back at normal speed. ${action}` : action} (key: ${box.dataset.key})`;
      button.setAttribute("aria-label", action);
      slider.value = level;
    }
    apply();
  }

  window.toggleMute = () => {
    if (kept.level === 0) keep(FIRST_LEVEL, false); else keep(kept.level, !kept.isMuted);
  };

  function giveBackFocus(box, slider) {
    // Dragging the slider takes the focus; the page's own keys need it back where it was.
    let before = null;
    slider.addEventListener("pointerdown", () => { before = document.activeElement; box.classList.add("held"); });
    slider.addEventListener("lostpointercapture", letGo);
    window.addEventListener("pointerup", letGo);
    window.addEventListener("pointercancel", letGo);
    function letGo() {
      if (!box.classList.contains("held")) return;
      box.classList.remove("held");
      if (document.activeElement !== slider) return;
      slider.blur();
      if (before !== slider && before !== document.body) before?.focus({ preventScroll: true });
    }
  }

  for (const { box, video } of boxes) {
    const button = Object.assign(document.createElement("button"), { type: "button" });
    const slider = Object.assign(document.createElement("input"), { type: "range", min: 0, max: 1, step: 0.05 });
    slider.setAttribute("aria-label", "Volume");
    box.append(button, slider);
    button.addEventListener("pointerdown", (event) => event.preventDefault());
    button.addEventListener("mousedown", (event) => event.preventDefault());  // the focus stays where it was
    button.addEventListener("click", window.toggleMute);
    slider.addEventListener("input", () => keep(Number(slider.value), false));
    slider.addEventListener("keydown", (event) => { if (SLIDER_KEYS.includes(event.key)) event.stopPropagation(); });
    giveBackFocus(box, slider);
    video.addEventListener("ratechange", draw);
    video.addEventListener("loadedmetadata", draw);
  }

  function allow() {
    if (!navigator.userActivation.hasBeenActive) return;  // Escape, for one, doesn't count
    isAllowed = true;
    for (const type of GESTURES) window.removeEventListener(type, allow, { capture: true });
    apply();
  }
  for (const type of GESTURES) window.addEventListener(type, allow, { capture: true });
  document.addEventListener("visibilitychange", apply);
  window.addEventListener("storage", (event) => { if (event.key === KEPT_AS) { kept = readKept(); draw(); } });

  async function sayWhenSilent() {
    const response = await fetch("/api/sound").catch(() => null);
    if (!response || !response.ok) return;
    withSound = (await response.json()).with_sound;
    draw();
  }

  draw();
  sayWhenSilent();
})();
