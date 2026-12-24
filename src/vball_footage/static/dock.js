// On every page: a small bar docked at the bottom right while the computer is working on a video, in any of them.
// Closed it is one line; open it shows what each part makes possible, and which videos wait in line.
(() => {
  const CHECK_MS = 5000;
  const OPEN_KEY = "dockIsOpen";
  const HIDDEN_KEY = "dockHidden";
  const MOST_HIDDEN = 50;
  const CLOSED_PX = 38;
  const DATE_FIRST = /^\d{4}-\d{2}-\d{2} · /;
  // `says` starts what the search prints (tracking.py, reid.py, find_body_poses.py).
  const PARTS = [
    { says: ["Looking for people", "Following"], doing: "Finding everyone", gives: "then you can name them", given: "Everyone is found: you can name them" },
    { says: ["Learning what"], doing: "Learning what they look like", gives: "then Check guesses opens", given: "Check guesses is ready" },
    { says: ["Looking at arms"], doing: "Looking at arms around the touches", gives: "for better guesses in Label rallies", given: "Label rallies has better guesses" },
  ];
  const STYLE = `
    .dock { position: fixed; right: 12px; bottom: 0; z-index: 70; width: min(440px, calc(100vw - 24px)); background: #2a2f38; color: #e8e8e8;
      border: 1px solid #5a5f67; border-bottom: 0; border-radius: 10px 10px 0 0; box-shadow: 0 -4px 18px #0008; font: 13px/1.4 system-ui, sans-serif; }
    .dock[hidden] { display: none; }
    .dock button { background: none; border: 0; color: inherit; font: inherit; cursor: pointer; padding: 0; }
    .dock .dockTop { display: flex; gap: 8px; width: 100%; padding: 7px 12px; text-align: left; box-sizing: border-box; }
    .dock .dockTop .what { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .dock .dockTop .left { color: #bdc1c6; white-space: nowrap; }
    .dock progress { display: block; width: 100%; height: 4px; accent-color: #8ab4f8; }
    .dock .dockJobs { max-height: 50vh; overflow: auto; }
    .dock .dockJob { padding: 8px 12px; border-top: 1px solid #44484f; }
    .dock .dockHead { display: flex; gap: 10px; }
    .dock .dockHead a { flex: 1; color: #8ab4f8; font-weight: 600; text-decoration: none; }
    .dock .dockHead a:hover { text-decoration: underline; }
    .dock .dockHead button { color: #bdc1c6; }
    .dock .dockHead button:hover { color: #fff; }
    .dock p, .dock ul { margin: 3px 0 0; padding: 0; color: #bdc1c6; list-style: none; }
    .dock .now { color: #e8e8e8; }
    .dock .done { color: #81c995; }
    .dock .failed { color: #f28b82; }`;
  const dock = document.createElement("section");
  dock.className = "dock";
  dock.hidden = true;
  dock.setAttribute("aria-label", "What is being processed");
  // Pressing something here must not take the cursor out of a box, or leave a button that Space would press again.
  dock.addEventListener("mousedown", (event) => event.preventDefault());
  let shown = "";
  let jobs = [];

  function element(tag, className, textContent = "") {
    return Object.assign(document.createElement(tag), { className, textContent });
  }

  function button(label, run, className = "") {
    const made = element("button", className, label);
    made.type = "button";
    made.addEventListener("click", run);
    return made;
  }

  function hasEnded(job) {
    return job.state === "done" || job.state === "failed";
  }

  function keyOf(job) {
    return `${job.video || job.name}-${job.ended_at}`;
  }

  function hiddenKeys() {
    return JSON.parse(localStorage.getItem(HIDDEN_KEY) || "[]");
  }

  function hide(job) {
    localStorage.setItem(HIDDEN_KEY, JSON.stringify([...hiddenKeys(), keyOf(job)].slice(-MOST_HIDDEN)));
    draw();
  }

  function partOf(job) {
    return Math.max(0, PARTS.findIndex((part) => part.says.some((start) => job.message.startsWith(start))));
  }

  function timeLeft(job) {
    return /\d+%.*/.exec(job.message)?.[0] || "";
  }

  function nameOf(job) {
    return job.name.replace(DATE_FIRST, "");
  }

  function headline(job) {
    if (job.state === "waiting") return "waiting in line";
    if (job.state === "failed") return "it stopped";
    if (job.state === "done") return "ready";
    return job.kind === "cut" ? "cutting into rallies" : PARTS[partOf(job)].doing.toLowerCase();
  }

  function progressBar(job) {
    const bar = document.createElement("progress");
    const percent = /(\d+)%/.exec(job.message);
    if (percent) Object.assign(bar, { max: 100, value: Number(percent[1]) });
    return bar;
  }

  function partsList(job) {
    const list = element("ul", "");
    const at = partOf(job);
    PARTS.forEach((part, index) => {
      const isNow = index === at;
      const text = index < at ? `✓ ${part.given}` : `${isNow ? "●" : "○"} ${part.doing}, ${part.gives}`;
      list.append(element("li", index < at ? "done" : isNow ? "now" : "", isNow && timeLeft(job) ? `${text} (${timeLeft(job)})` : text));
    });
    return list;
  }

  function details(job) {
    if (job.state === "waiting") return element("p", "", "Waiting in line. It starts by itself.");
    if (job.state === "done") return element("p", "done", "✓ Everything is ready");
    if (job.state === "failed") return element("p", "failed", `It stopped: ${job.message || "no reason given"}`);
    return job.kind === "cut" ? element("p", "", job.message) : partsList(job);
  }

  async function leaveLine(job) {
    await fetch("/api/find_players/leave", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ video: job.video }) }).catch(() => null);
    await look();
  }

  function row(job) {
    const made = element("div", "dockJob");
    const head = element("div", "dockHead");
    const name = element(job.video ? "a" : "span", "", nameOf(job));
    if (job.video) name.href = `/edit?video=${encodeURIComponent(job.video)}`;  // goes on to the next step left to do
    head.append(name);
    if (job.state === "waiting") head.append(button("Take out of the line", () => leaveLine(job)));
    if (hasEnded(job)) head.append(button("Hide", () => hide(job)));
    made.append(head, details(job));
    if (job.state === "running") made.append(progressBar(job));
    return made;
  }

  function setRoom(pixels) {
    // Pages that fill the window end above the closed bar, so it covers nothing in them.
    const room = `${pixels}px`;
    if (document.body.style.getPropertyValue("--dockRoom") === room) return;
    document.body.style.setProperty("--dockRoom", room);
    window.dispatchEvent(new Event("resize"));
  }

  function draw() {
    const hidden = hiddenKeys();
    const visible = jobs.filter((job) => !hasEnded(job) || !hidden.includes(keyOf(job)));
    dock.hidden = visible.length === 0;
    setRoom(dock.hidden ? 0 : CLOSED_PX);
    document.body.style.setProperty("--dockHeight", "0px");
    if (dock.hidden) return;
    const isOpen = localStorage.getItem(OPEN_KEY) === "yes";
    const first = visible[0];
    const others = visible.length - 1;
    const top = button("", () => { localStorage.setItem(OPEN_KEY, isOpen ? "no" : "yes"); draw(); }, "dockTop");
    top.setAttribute("aria-expanded", String(isOpen));
    top.append(element("span", "what", isOpen ? "Processing" : `${nameOf(first)}: ${headline(first)}`),
      element("span", "left", isOpen ? "" : [first.state === "running" ? timeLeft(first) : "", others ? `+${others}` : ""].filter(Boolean).join(" · ")),
      element("span", "", isOpen ? "▾" : "▴"));
    dock.replaceChildren(top);
    if (isOpen) {
      const list = element("div", "dockJobs");
      list.append(...visible.map(row));
      dock.append(list);
    } else if (first.state === "running") dock.append(progressBar(first));
    document.body.style.setProperty("--dockHeight", `${dock.offsetHeight}px`);
  }

  async function look() {
    const response = await fetch("/api/processing").catch(() => null);
    if (!response || !response.ok) return;
    const text = await response.text();
    if (text === shown) return;
    shown = text;
    jobs = JSON.parse(text).jobs;
    draw();
  }

  document.head.append(element("style", "", STYLE));
  document.body.append(dock);
  window.addEventListener("storage", draw);  // opened, closed or hidden in another tab
  look();
  setInterval(look, CHECK_MS);
})();
