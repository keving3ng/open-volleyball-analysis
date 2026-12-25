// The bar at the top of every page of a video: the steps in order, what to do in this one, and a button to the next.
// Which steps are done comes from the server (guide.py); which one you are on is `step` in the address.
(() => {
  const REFRESH_MS = 5000;
  const DATE_FIRST = /^\d{4}-\d{2}-\d{2} · /;  // the whole name is in its tooltip
  const NAMED_ENOUGH = "80%";  // MOST_NAMED in guide.py
  const PAGES = { "/people": "names", "/rallies": "rallies", "/check": "check", "/stats": "stats" };
  const PLACES = {
    court: (editor) => `${editor}mode=court&step=court`,
    trim: (editor) => `${editor}panel=trim-start&step=trim`,
    clips: (editor) => `${editor}step=clips`,
    find: (editor) => `${editor}step=find`,
    names: () => `/people?${ofThisVideo()}step=names`,
    guesses: (editor) => `${editor}mode=players&step=guesses`,
    rallies: () => `/rallies?${ofThisVideo()}step=rallies`,
    check: () => `/check?${ofThisVideo()}step=check`,
    stats: () => `/stats?${ofThisVideo()}step=stats`,
  };
  const CHECK_KNOWN_COURT = "You fitted this court in another video, filmed from the same spot. Check that the lines sit on the paint, then press Next.";
  const WHAT_TO_DO = {
    court: "Click the top of the net and any four painted spots you can see, then pull any line that is off onto the paint. This is how players are told from spectators. Changes save by themselves.",
    trim: "Cut off the warm-up before the first serve and anything after the last point. Play to each moment and press Match starts here (S) or Match ends here (E), or drag the white handles. Next saves it, and drops clips outside.",
    clips: "Go through every clip: drag its ends or press Fix start or end (A), then Looks right (L), or Not a clip (X). If a clip has two rallies, go to where the first one ends and press Split here (S). One you play to its end is marked Looks right by itself. We’re least sure of the orange ones. Add any rally that was missed with Add rally (N). Fast-forward between clips (G) shows what’s between them on the way.",
    find: "The computer looks through the video and follows each player, which takes about as long as the video, sometimes twice that. Press Find players to start.",
    names: "Name each person once: type a name and press Enter. Press Other team for opponents, and leave repeats and anyone you don’t care about. If a card shows two people, click the pictures of the second one, then Split. Then press Done: that names everyone’s other cards and clips.",
    guesses: "Click the pictures that aren’t them, then press Enter to name the rest. Not sure? Click it: it stays unnamed or comes back under another player. Opponents and spectators are set aside for good.",
    rallies: "For each rally, say who touched the ball at each marked moment, then how the rally ended.",
    check: "These can’t be right by the rules, or rarely are. Watch each one, then fix it, or say it’s right as it is.",
    stats: "Watch the match: pick a player, a kind of touch or how points ended, and what matches plays one after another.",
  };
  const isMac = /Mac|iPhone|iPad/.test(navigator.platform);
  const NEXT_KEY = isMac ? "⌘ ↵" : "Ctrl ↵";
  const SKIPPED_KEY = `skipped-guesses-${document.documentElement.dataset.video}`;
  const ACTIONS = {
    trim: { label: "Nothing to trim", run: () => finishAndGo(state.steps.find((step) => step.name === "trim")) },
    clips: { label: "Go to the next clip", run: () => document.getElementById("nextCheck").click() },
    find: { label: "Find players", run: findPlayers },
    stats: { label: "Export the video", run: () => { window.location.href = `${editorAddress()}step=stats&dialog=export`; } },
  };
  const STYLE = `
    .guide { position: sticky; top: 0; z-index: 60; background: #1d2024; border-bottom: 1px solid #3a3e45; padding: 8px 16px;
      font: 14px system-ui, sans-serif; color: #e8e8e8; }
    .guide .steps { display: flex; flex-wrap: wrap; gap: 4px; }
    .guide .steps { align-items: center; }
    .guide .videos { color: #9aa0a6; text-decoration: none; padding: 4px 9px 4px 0; }
    .guide .videos:hover { color: #e8e8e8; }
    .guide .videoName { flex: 1 1 0; min-width: 120px; text-align: right; color: #9aa0a6; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .guide button { background: none; color: #9aa0a6; border: 1px solid transparent; border-radius: 6px; padding: 4px 9px;
      font: inherit; cursor: pointer; }
    .guide button:hover { border-color: #8ab4f8; }
    .guide button:disabled { opacity: 0.45; cursor: not-allowed; border-color: transparent; }
    .guide .steps button.done { color: #81c995; }
    .guide .steps button.current { background: #33373d; color: #fff; font-weight: 600; }
    .guide .steps button.teamsButton { border-color: #5a5f67; color: #e8e8e8; }
    .guide .now { display: flex; flex-wrap: wrap; gap: 8px 12px; align-items: center; margin-top: 6px; }
    .guide .now[hidden] { display: none; }
    .guide .what { flex: 1 1 420px; line-height: 1.4; }
    .guide .left { color: #ffdc3c; white-space: nowrap; }
    .guide .now button { border-color: #5a5f67; color: #e8e8e8; padding: 7px 12px; }
    .guide .working { flex: 1 1 420px; display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 6px 12px; align-items: center; }
    .guide .working strong { font-size: 16px; }
    .guide .working :is(progress, .detail) { grid-column: 2; }
    .guide .working progress { width: 100%; height: 10px; accent-color: #8ab4f8; }
    .guide .working .detail { color: #bdc1c6; }
    .guide .working .spinner { width: 18px; height: 18px; border: 3px solid #5a5f67; border-top-color: #8ab4f8; border-radius: 50%;
      animation: guideSpin 1s linear infinite; }
    .guideWaiting { max-width: 560px; margin: 14vh auto 0; padding: 28px; background: #1d2024; border: 1px solid #3a3e45; border-radius: 12px;
      font: 15px/1.5 system-ui, sans-serif; color: #e8e8e8; display: grid; gap: 14px; justify-items: start; }
    .guideWaiting h1 { font-size: 20px; margin: 0; }
    .guideWaiting p { margin: 0; color: #bdc1c6; }
    .guideWaiting progress { width: 100%; height: 12px; accent-color: #8ab4f8; }
    .guideWaiting button { background: #2a2d32; color: #e8e8e8; border: 1px solid #5a5f67; border-radius: 6px; padding: 8px 12px; font: inherit; cursor: pointer; }
    body.isWaitingForGuesses > :not(.guide, .guideWaiting, script) { display: none !important; }
    @keyframes guideSpin { to { transform: rotate(1turn); } }
    .guide .otherTab { display: flex; flex-wrap: wrap; gap: 8px 12px; align-items: center; margin-top: 6px; color: #ffb74d; }
    .guide .otherTab[hidden] { display: none; }
    .guide .otherTab button { border-color: #5a5f67; color: #e8e8e8; }
    .guide kbd { margin-left: 8px; padding: 0 5px; border: 1px solid currentColor; border-radius: 3px; background: none; color: inherit; font: 12px/16px ui-monospace, monospace; opacity: 0.75; }
    .guide .now button.main { background: #8ab4f8; border-color: #8ab4f8; color: #10131a; font-weight: 600; }`;

  // The video this page was opened for. Opening another in a second tab switches the server to that one, so every
  // save says which video it is for, and the server refuses one meant for another.
  // Back can bring a page out of memory as it was, without what was changed since.
  window.addEventListener("pageshow", (event) => { if (event.persisted) window.location.reload(); });

  const pageVideo = document.documentElement.dataset.video;
  const sendRequest = window.fetch.bind(window);
  if (pageVideo) {
    window.fetch = (path, options = {}) => sendRequest(path, (options.method || "GET") === "GET" ? options
      : { ...options, headers: { ...options.headers, "X-Video": encodeURIComponent(pageVideo) } });
  }

  // Each save holds all of a page's labels, so with this video open in two tabs the last one to save wins. Every tab
  // that can change it holds a shared lock, which the browser lets go of when the tab closes.
  const LOCK_NAME = `changing-video-${pageVideo}`;
  const canChangeVideo = pageVideo && navigator.locks && window.location.pathname !== "/stats";
  const otherTabNote = document.createElement("div");
  otherTabNote.className = "otherTab";
  otherTabNote.hidden = true;
  let wasOpenElsewhere = false;

  async function lookForOtherTabs() {
    if (!canChangeVideo) return;
    const { held } = await navigator.locks.query();
    const isOpenElsewhere = held.filter((lock) => lock.name === LOCK_NAME).length > 1;
    if (!isOpenElsewhere && !wasOpenElsewhere) return;
    wasOpenElsewhere = true;
    showOtherTab(isOpenElsewhere);
  }

  function showOtherTab(isOpenElsewhere) {
    const text = document.createElement("span");
    text.textContent = isOpenElsewhere
      ? "This video is also open in another tab. Close one of them: a save in one can undo what you did in the other."
      : "This video was open in another tab too. Reload before you go on, so you don’t undo what was done there.";
    if (otherTabNote.textContent.startsWith(text.textContent)) return;
    otherTabNote.replaceChildren(text);
    if (!isOpenElsewhere) otherTabNote.append(button("Reload", () => window.location.reload()));
    otherTabNote.hidden = false;
    fitPage();
  }

  let state = null;
  let problem = "";
  let isWaitingForGuesses = false;  // naming is finished: Check guesses opens by itself once it can
  const bar = document.createElement("nav");
  bar.className = "guide";
  bar.setAttribute("aria-label", "Steps for this video");

  // A video opened without a step or a moment goes straight to the first step left to do.
  const opening = new URLSearchParams(window.location.search);
  const startsAtNextStep = ["/", "/edit"].includes(window.location.pathname) && !opening.has("step") && !opening.has("t");

  function editorAddress() {
    return pageVideo ? `/edit?${ofThisVideo()}` : "/?";
  }

  function ofThisVideo() {
    return pageVideo ? `video=${encodeURIComponent(pageVideo)}&` : "";
  }

  function stepHere() {
    return new URLSearchParams(window.location.search).get("step") || PAGES[window.location.pathname] || null;
  }

  function guessesPending() {
    return state.find_players.state === "running" && !state.guesses_ready;
  }

  const GUESSES_PENDING = "The name guesses are still being prepared";

  // What still keeps a step shut, or "" when it can be opened. Steps open in order, each once those before it are
  // complete; one already done stays open. The match view needs only the clips, not the labels.
  function whatBlocks(step) {
    if (step.done) return "";
    const before = state.steps.slice(0, state.steps.indexOf(step));
    const needed = step.name === "stats" ? before.filter((earlier) => ["court", "trim", "clips"].includes(earlier.name)) : before;
    const missing = needed.find((earlier) => !earlier.done);
    if (missing) return `Finish “${missing.title}” first`;
    if (step.name === "guesses" && guessesPending()) return GUESSES_PENDING;
    return "";
  }

  function stepToDo() {
    const index = state.steps.findIndex((step) => !step.done);
    if (index < 0) return state.steps[state.steps.length - 1];
    // The first one left can still be waiting for its guesses: stay on the step before it until they're ready.
    return whatBlocks(state.steps[index]) ? state.steps[index - 1] : state.steps[index];
  }

  function picturesLeft() {
    return window.guessPicturesLeft ? window.guessPicturesLeft() : null;
  }

  // Whether everything in a step was gone through, where only its page can tell; the server is told on the way out.
  function canCallFinished(step) {
    if (step.name === "guesses") return !guessesPending() && picturesLeft() === 0;
    if (step.name === "trim") return isTrimUnsaved();
    if (step.name === "court") return isKnownCourt();
    return step.name === "names" && Boolean(window.nobodyLeftToName && window.nobodyLeftToName());
  }

  function isKnownCourt() {
    return Boolean(window.isKnownCourt && window.isKnownCourt());
  }

  function isTrimUnsaved() {
    return Boolean(window.isTrimUnsaved && window.isTrimUnsaved());
  }

  async function goTo(name) {
    // The next page must not load before what this one is still saving has landed.
    if (window.savesUnderWay) await window.savesUnderWay();
    window.location.href = PLACES[name](editorAddress());
  }

  function button(label, onClick, className = "") {
    const node = document.createElement("button");
    node.textContent = label;
    node.className = className;
    node.addEventListener("click", () => { node.blur(); onClick(); });
    return node;
  }

  function send(path, body) {
    return fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .catch(() => null);
  }

  // Finding players is the computer's step: once they are found there is nothing to do in it, so it is passed over.
  function isPassedOver(step) {
    return step.name === "find" && step.done;
  }

  function stepAfter(step) {
    return state.steps.slice(state.steps.indexOf(step) + 1).find((later) => !isPassedOver(later));
  }

  function isFindingPlayers() {
    return ["running", "waiting"].includes(state.find_players.state);
  }

  async function findPlayers() {
    const response = await send("/api/find_players", {});
    problem = response && response.ok ? "" : "Couldn't start. It may be running already.";
    await refresh();
  }

  window.goOnToGuesses = async () => {
    const naming = state.steps.find((step) => step.name === "names");
    if (!naming.done) {
      const response = await send("/api/guide/finish", { step: naming.name });
      if (!response || !response.ok) { problem = "Not saved: the editor server didn't answer."; draw(); return; }
    }
    await refresh();
    if (!guessesPending()) { goTo("guesses"); return; }
    isWaitingForGuesses = true;
    draw();
  };

  function drawWaiting() {
    document.querySelector(".guideWaiting")?.remove();
    document.body.classList.toggle("isWaitingForGuesses", isWaitingForGuesses);
    if (!isWaitingForGuesses) return;
    const screen = element("section", "guideWaiting");
    screen.setAttribute("role", "status");
    const { message } = state.find_players;
    screen.append(element("h1", "", "Names saved. Getting the guesses ready…"), progressBar(message),
      element("p", "", message || "Starting"),
      element("p", "", "Check guesses opens here by itself when they’re ready. You can also leave: it carries on, as long as the app stays open."),
      button("Back to the names", () => { isWaitingForGuesses = false; draw(); }));
    bar.after(screen);
  }

  function progressBar(message) {
    const progress = document.createElement("progress");
    const percent = /(\d+)%/.exec(message);
    if (percent) Object.assign(progress, { max: 100, value: Number(percent[1]) });  // without a value it shows only that it is busy
    return progress;
  }

  async function leaveFor(step, next) {
    if (step.name === "names" && window.finishNaming) {
      if (await window.finishNaming()) await window.goOnToGuesses();
      return;
    }
    if (step.done && next.name === "find" && !isFindingPlayers()) await findPlayers();  // pressing Next is asking for it
    // Changes made to the court or trim after saving them are saved on the way out.
    if (step.name === "court" && window.saveCourtForGuide) {
      if (!await window.saveCourtForGuide()) return;
    } else if (step.name === "trim" && window.saveTrimForGuide) {
      if (!await window.saveTrimForGuide()) return;
    } else if (!step.done) {
      await finishAndGo(step);
      return;
    }
    goTo(next.name);
  }

  async function finishAndGo(step) {
    const response = await send("/api/guide/finish", { step: step.name });
    if (!response || !response.ok) { problem = "Not saved: the editor server didn't answer."; draw(); return; }
    goTo(stepAfter(step).name);
  }

  function preparingNext() {
    // Naming and the last part of the player search go on side by side.
    if (!guessesPending()) return "";
    const done = /\d+%.*/.exec(state.find_players.message);
    return `. Meanwhile, the next step is being prepared${done ? `: ${done[0]}` : ""}`;
  }

  function progressText(step) {
    if (problem) return problem;
    if (step.name === "rallies" && wereGuessesSkipped) return `No guesses to check, so that step is done. ${step.progress}`;
    if (step.name === "names") return `${step.progress}${step.done || canCallFinished(step) ? "" : `, ${NAMED_ENOUGH} needed`}${preparingNext()}`;
    if (step.name === "guesses" && picturesLeft()) return `${picturesLeft()} pictures left. ${step.progress}`;
    if (step.name !== "find") return step.progress;
    const job = state.find_players;
    if (step.done && job.state === "running") return "Players found. Name guesses are still being prepared";
    if (step.done) return "Players found";
    if (job.state === "failed") return `It stopped: ${job.message}`;
    return step.progress;
  }

  function draw() {
    const here = stepHere();
    const shown = state.steps.find((step) => step.name === here) || stepToDo();
    const steps = document.createElement("div");
    steps.className = "steps";
    state.steps.forEach((step, index) => {
      const chip = button(`${step.done ? "✓" : index + 1} ${step.title}`, () => goTo(step.name),
        `${step.done ? "done" : ""} ${step === shown ? "current" : ""}`);
      if (step === shown) chip.setAttribute("aria-current", "step");
      chip.title = step === shown ? "" : whatBlocks(step);
      if (isPassedOver(step)) chip.title = "Players are found: nothing to do here";
      chip.disabled = chip.title !== "";
      steps.append(chip);
    });
    // The same way out and the same name on every page, so it is always clear which video this is.
    if (state.library) steps.prepend(Object.assign(document.createElement("a"), { className: "videos", href: "/", textContent: "← Videos" }));
    if (state.name) steps.append(Object.assign(document.createElement("span"), { className: "videoName", textContent: state.name.replace(DATE_FIRST, ""), title: state.name }));
    if (state.steps.find((step) => step.name === "find").done) steps.append(button("Teams", () => window.openTeams(), "teamsButton"));
    document.title = [shown.title, state.name].filter(Boolean).join(" · ");
    const now = document.createElement("div");
    now.className = "now";
    if (isWaitingForGuesses) now.hidden = true;
    if (shown.name === "find" && isFindingPlayers() && !shown.done) now.append(findingPlayers());
    else now.append(...whatToDo(shown));
    if (here !== shown.name) now.append(button(`Start: ${shown.title}`, () => goTo(shown.name), "main"));
    else now.append(...buttonsFor(shown));
    bar.replaceChildren(steps, now, otherTabNote);
    drawWaiting();
    fitPage();
  }

  function element(tag, className, textContent = "") {
    return Object.assign(document.createElement(tag), { className, textContent });
  }

  function whatToDo(step) {
    if (step.name === "court" && isKnownCourt()) return [element("span", "what", CHECK_KNOWN_COURT), element("span", "left", "not saved yet")];
    const what = isPassedOver(step) ? "Players are found. Go on to naming them." : WHAT_TO_DO[step.name];
    return [element("span", "what", what), element("span", "left", progressText(step))];
  }

  function findingPlayers() {
    const isOurs = state.find_players.state === "running";
    const working = element("div", "working");
    working.setAttribute("role", "status");
    const bar = progressBar(isOurs ? state.find_players.message : "");
    const detail = isOurs ? state.find_players.message || "Starting" : "Another video’s players are being found first. This one starts by itself after that";
    working.append(element("span", "spinner"), element("strong", "", isOurs ? "Finding players…" : "Waiting in line"), bar,
      element("span", "detail", `${detail}. ${isOurs ? "Then you can name everyone, while the rest is prepared. You can leave this page: it carries on, as long as the app stays open" : "You can leave this page"}.`));
    return working;
  }

  async function comeBack() {
    // Without leaving the page: it may hold changes that are not saved yet.
    await sendRequest(`/edit?video=${encodeURIComponent(pageVideo)}`).catch(() => null);
    await refresh();
  }

  function showOtherVideoIsOpen() {
    isWaitingForGuesses = false;
    drawWaiting();
    state = null;  // so everything is drawn again once this video is back
    const now = document.createElement("div");
    now.className = "now";
    now.append(Object.assign(document.createElement("span"), { className: "left",
      textContent: "Another video was opened in another tab. Nothing you change here is saved until you come back to this one." }),
    button("Come back to this video", comeBack, "main"));
    bar.replaceChildren(now);
    fitPage();
  }

  function buttonsFor(step) {
    const buttons = [];
    const action = ACTIONS[step.name];
    const busy = step.name === "find" && isFindingPlayers();
    const wouldLoseTrim = step.name === "trim" && isTrimUnsaved();  // "Nothing to trim", when something was
    if (action && !busy && !wouldLoseTrim && (!step.done || step.name === "stats")) buttons.push(button(action.label, action.run, "main"));
    const next = stepAfter(step);
    if (!next) return buttons;
    const onward = button(`Next: ${next.title}`, () => leaveFor(step, next), step.done || !action || wouldLoseTrim ? "main" : "");
    // Next from the names opens the waiting screen while the guesses are still being prepared.
    if (step.done) onward.title = step.name === "names" && whatBlocks(next) === GUESSES_PENDING ? "" : whatBlocks(next);
    else if (!canCallFinished(step)) onward.title = `Finish “${step.title}” first`;
    onward.disabled = onward.title !== "";
    onward.id = "nextStep";
    onward.setAttribute("aria-keyshortcuts", isMac ? "Meta+Enter" : "Control+Enter");
    onward.append(Object.assign(document.createElement("kbd"), { textContent: NEXT_KEY, ariaHidden: "true" }));
    buttons.push(onward);
    return buttons;
  }

  function pressNext(event) {
    if (event.key !== "Enter" || !(event.metaKey || event.ctrlKey) || event.isComposing) return;
    const onward = bar.querySelector("#nextStep");
    if (!onward || document.querySelector("dialog:modal")) return;
    event.preventDefault();
    event.stopPropagation();
    if (event.repeat) return;
    if (onward.disabled) bar.querySelector(".left").textContent = onward.title;
    else onward.click();
  }

  let isGuessPageNew = stepHere() === "guesses";

  function passOverEmptyGuesses() {
    if (!isGuessPageNew || !state || picturesLeft() === null) return;
    if (picturesLeft() > 0) isGuessPageNew = false;
    if (!window.hasNoGuessesToCheck()) return;
    const step = state.steps.find((each) => each.name === "guesses");
    if (step.done || !canCallFinished(step) || whatBlocks(step)) return;
    isGuessPageNew = false;
    sessionStorage.setItem(SKIPPED_KEY, "yes");
    finishAndGo(step);
  }

  for (const kind of ["pointerdown", "keydown"]) document.addEventListener(kind, () => { isGuessPageNew = false; }, { capture: true, once: true });

  const wereGuessesSkipped = stepHere() === "rallies" && sessionStorage.getItem(SKIPPED_KEY) !== null;
  if (wereGuessesSkipped) sessionStorage.removeItem(SKIPPED_KEY);

  function fitPage() {
    const height = `${bar.offsetHeight}px`;
    if (document.body.style.getPropertyValue("--guideHeight") === height) return;
    document.body.style.setProperty("--guideHeight", height);
    window.dispatchEvent(new Event("resize"));  // court fitting lays itself out under the bar
  }

  window.refreshGuide = async () => {
    await refresh();
    if (state) draw();  // what a page knows (nobody left to name) can change without the server's answer changing
    passOverEmptyGuesses();
  };

  async function refresh() {
    lookForOtherTabs();
    const response = await fetch("/api/guide").catch(() => null);
    if (!response || !response.ok) return;
    const latest = await response.json();
    if (pageVideo && latest.video !== pageVideo) { showOtherVideoIsOpen(); return; }
    if (JSON.stringify(latest) === JSON.stringify(state) && !problem) return;
    const first = state === null;
    state = latest;
    if (isWaitingForGuesses && !guessesPending()) { goTo("guesses"); return; }
    const opened = state.steps.find((step) => step.name === stepHere());
    if (opened && isPassedOver(opened)) {
      window.location.replace(PLACES[stepAfter(opened).name](editorAddress()));
      return;
    }
    if (first && (startsAtNextStep || (opened && whatBlocks(opened)))) {
      window.location.replace(PLACES[stepToDo().name](editorAddress()));
      return;
    }
    for (const link of document.querySelectorAll("a[data-editor-link]")) link.href = editorAddress() + link.dataset.editorLink;
    draw();
  }

  document.head.append(Object.assign(document.createElement("style"), { textContent: STYLE }));
  const pagePadding = getComputedStyle(document.body);  // the bar spans the window whatever the page's own padding
  bar.style.margin = `-${pagePadding.paddingTop} -${pagePadding.paddingRight} ${pagePadding.paddingTop} -${pagePadding.paddingLeft}`;
  document.body.prepend(bar);
  window.addEventListener("resize", () => { if (state) fitPage(); });
  document.addEventListener("keydown", pressNext, { capture: true });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  if (canChangeVideo) navigator.locks.request(LOCK_NAME, { mode: "shared" }, () => new Promise(() => {}));
  refresh();
  setInterval(() => { if (!document.hidden) refresh(); }, REFRESH_MS);
})();
