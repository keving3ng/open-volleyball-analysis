// The bar at the top of every page of a video: the steps in order, what to do in this one, and a button to the next.
// Which steps are done comes from the server (guide.py); which one you are on is `step` in the address.
(() => {
  const REFRESH_MS = 5000;
  const PAGES = { "/people": "names", "/outcomes": "outcomes", "/touches": "touches", "/stats": "stats" };
  const PLACES = {
    court: (editor) => `${editor}mode=court&step=court`,
    trim: (editor) => `${editor}panel=trim-start&step=trim`,
    clips: (editor) => `${editor}step=clips`,
    find: (editor) => `${editor}step=find`,
    names: () => "/people?step=names",
    guesses: (editor) => `${editor}mode=players&step=guesses`,
    outcomes: () => "/outcomes?step=outcomes",
    touches: () => "/touches?step=touches",
    stats: () => "/stats?step=stats",
  };
  const WHAT_TO_DO = {
    court: "Drag the yellow corners onto the court lines, and the net points onto the posts. This is how players are told from spectators. If the camera was moved partway, go there and press Camera moved here.",
    trim: "Cut off the warm-up before the first serve and anything after the last point. Play to the moment, press Start or End, then Set. Clips outside the trim are dropped when it's saved.",
    clips: "Look at each clip marked “check”. Press Looks right (L) or Not a clip (X), or fix its start and end. Add any rally that was missed with New clip here (N).",
    find: "Nothing to do here but wait: the computer looks through the video and follows each player. It takes about as long as the whole video, sometimes twice that. You can leave this page; the next step unlocks when players are found.",
    names: "Name each person once: type a name and press Enter. Press Other team for opponents, and leave repeats and anyone you don’t care about. If a card shows two people, click the pictures of the second one, then Split. Then press Fill in the rest to name everyone’s other cards and clips.",
    guesses: "Clips it wasn’t sure about, one player at a time. Take out the wrong pictures and confirm the rest. Stop when what’s left isn’t worth it.",
    outcomes: "For each rally, press N or F for the side that won the point, then how it ended.",
    touches: "For each rally, say who touched the ball at each marked moment.",
    stats: "See each player’s time and place on court, or export the video.",
  };
  const ACTIONS = {
    clips: { label: "Go to the next one to check", run: () => document.getElementById("nextCheck").click() },
    find: { label: "Find players", run: findPlayers },
    guesses: { label: "Check guesses", run: checkGuesses },
    stats: { label: "Export the video", run: () => { window.location.href = `${editorAddress()}step=stats&dialog=export`; } },
  };
  const STYLE = `
    .guide { position: sticky; top: 0; z-index: 60; background: #1d2024; border-bottom: 1px solid #3a3e45; padding: 8px 16px;
      font: 14px system-ui, sans-serif; color: #e8e8e8; }
    .guide .steps { display: flex; flex-wrap: wrap; gap: 4px; }
    .guide button { background: none; color: #9aa0a6; border: 1px solid transparent; border-radius: 6px; padding: 4px 9px;
      font: inherit; cursor: pointer; }
    .guide button:hover { border-color: #8ab4f8; }
    .guide .steps button.done { color: #81c995; }
    .guide .steps button.current { background: #33373d; color: #fff; font-weight: 600; }
    .guide .now { display: flex; flex-wrap: wrap; gap: 8px 12px; align-items: center; margin-top: 6px; }
    .guide .what { flex: 1 1 420px; line-height: 1.4; }
    .guide .left { color: #ffdc3c; white-space: nowrap; }
    .guide .now button { border-color: #5a5f67; color: #e8e8e8; padding: 7px 12px; }
    .guide .now button.main { background: #8ab4f8; border-color: #8ab4f8; color: #10131a; font-weight: 600; }`;

  let state = null;
  let problem = "";
  const bar = document.createElement("nav");
  bar.className = "guide";
  bar.setAttribute("aria-label", "Steps for this video");

  // A video opened without a step or a moment goes straight to the first step left to do.
  const opening = new URLSearchParams(window.location.search);
  const startsAtNextStep = ["/", "/edit"].includes(window.location.pathname) && !opening.has("step") && !opening.has("t");

  function editorAddress() {
    return state.video ? `/edit?video=${encodeURIComponent(state.video)}&` : "/?";
  }

  function stepHere() {
    return new URLSearchParams(window.location.search).get("step") || PAGES[window.location.pathname] || null;
  }

  function goTo(name) {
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

  async function findPlayers() {
    const response = await send("/api/find_players", {});
    problem = response && response.ok ? "" : "Couldn't start. Another video may still be running.";
    await refresh();
  }

  function checkGuesses() {
    const guesses = document.getElementById("acceptRally");
    problem = guesses.disabled ? "No guesses yet: name someone first, or wait while the pictures are compared." : "";
    draw();
    guesses.click();
  }

  async function leaveFor(step, next) {
    // The court is saved on the way out; any other unfinished step is one the person says is enough.
    if (step.name === "court" && window.saveCourtForGuide) {
      if (!await window.saveCourtForGuide()) return;
    } else if (step.name === "trim" && window.saveTrimForGuide) {
      if (!await window.saveTrimForGuide()) return;
      await send("/api/guide/finish", { step: step.name });
    } else if (!step.done) {
      const response = await send("/api/guide/finish", { step: step.name });
      if (!response || !response.ok) { problem = "Not saved: the editor server didn't answer."; draw(); return; }
    }
    goTo(next.name);
  }

  function progressText(step) {
    if (problem) return problem;
    if (step.name !== "find") return step.progress;
    const job = state.find_players;
    if (step.done && job.state === "running") return "Players found. Name guesses are still being prepared";
    if (step.done) return "Players found";
    if (job.state === "running") return `Finding players… ${job.message}`;
    if (job.state === "failed") return `It stopped: ${job.message}`;
    if (job.state === "busy") return "Waiting: another video's players are being found";
    return step.progress;
  }

  function nextLabel(step, next) {
    if (step.name === "court" || step.name === "trim") return `Save and go to: ${next.title}`;
    return step.done ? `Next: ${next.title}` : `Done with this, next: ${next.title}`;
  }

  function draw() {
    const here = stepHere();
    const shown = state.steps.find((step) => step.name === here) || state.steps.find((step) => !step.done);
    const steps = document.createElement("div");
    steps.className = "steps";
    state.steps.forEach((step, index) => {
      const chip = button(`${step.done ? "✓" : index + 1} ${step.title}`, () => goTo(step.name),
        `${step.done ? "done" : ""} ${step === shown ? "current" : ""}`);
      if (step === shown) chip.setAttribute("aria-current", "step");
      steps.append(chip);
    });
    const now = document.createElement("div");
    now.className = "now";
    now.append(Object.assign(document.createElement("span"), { className: "what", textContent: WHAT_TO_DO[shown.name] }),
      Object.assign(document.createElement("span"), { className: "left", textContent: progressText(shown) }));
    if (here !== shown.name) now.append(button(`Start: ${shown.title}`, () => goTo(shown.name), "main"));
    else now.append(...buttonsFor(shown));
    bar.replaceChildren(steps, now);
    fitPage();
  }

  function buttonsFor(step) {
    const buttons = [];
    const action = ACTIONS[step.name];
    const busy = step.name === "find" && ["running", "busy"].includes(state.find_players.state);
    if (action && !busy && (!step.done || step.name === "stats")) buttons.push(button(action.label, action.run, "main"));
    const next = state.steps[state.steps.indexOf(step) + 1];
    // Once people are found, naming can start while the rest of the search (what each person looks like) runs on.
    if (next && (step.done || !busy)) buttons.push(button(nextLabel(step, next), () => leaveFor(step, next), step.done || !action ? "main" : ""));
    return buttons;
  }

  function fitPage() {
    const height = `${bar.offsetHeight}px`;
    if (document.body.style.getPropertyValue("--guideHeight") === height) return;
    document.body.style.setProperty("--guideHeight", height);
    window.dispatchEvent(new Event("resize"));  // court fitting lays itself out under the bar
  }

  window.refreshGuide = refresh;

  async function refresh() {
    const response = await fetch("/api/guide").catch(() => null);
    if (!response || !response.ok) return;
    const latest = await response.json();
    if (JSON.stringify(latest) === JSON.stringify(state) && !problem) return;
    const first = state === null;
    state = latest;
    if (first && startsAtNextStep) {
      const next = state.steps.find((step) => !step.done) || state.steps[state.steps.length - 1];
      window.location.replace(PLACES[next.name](editorAddress()));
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
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  refresh();
  setInterval(() => { if (!document.hidden) refresh(); }, REFRESH_MS);
})();
