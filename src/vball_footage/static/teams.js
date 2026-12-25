// The Teams window, opened from the bar at the top of any step: a picture with everybody in it, and everyone named, to
// drag between the two teams. Opens sorted already: as last saved, or else by the side each person stands on.
(() => {
  const PICTURE_WIDTH = 1920, PICTURE_HEIGHT = 1080;  // boxes are in these pixels, whatever the video's size
  const NEARLY_A_TEAM = 5;  // named opponents, from which it is likely everyone gets a name
  const STYLE = `
    .teams { width: min(1180px, 94vw); max-height: 94vh; box-sizing: border-box; padding: 16px; background: #1b1d21; color: #e8e8e8;
      border: 1px solid #44484f; border-radius: 10px; font: 14px system-ui, sans-serif; }
    .teams::backdrop { background: #000a; }
    .teams [hidden] { display: none !important; }
    .teams h1 { font-size: 18px; margin: 0; }
    .teams p { margin: 6px 0 10px; color: #bdc1c6; }
    .teams .teamsBody { display: grid; grid-template-columns: minmax(0, 1.5fr) minmax(300px, 1fr); gap: 16px; }
    .teams .teamsPicture { position: relative; aspect-ratio: 16 / 9; background: #000; }
    .teams .teamsPicture img { width: 100%; height: 100%; display: block; }
    .teams .who { position: absolute; border: 2px solid #9aa0a6; border-radius: 3px; pointer-events: none; }
    .teams .who span { position: absolute; left: -2px; bottom: 100%; padding: 1px 5px; border-radius: 3px 3px 0 0; font-size: 12px; font-weight: 600;
      white-space: nowrap; background: #9aa0a6; color: #10131a; }
    .teams .who.ours { border-color: #81c995; } .teams .who.ours span { background: #81c995; }
    .teams .who.theirs { border-color: #ffa657; } .teams .who.theirs span { background: #ffa657; }
    .teams .who.pointed { border-color: #ffdc3c; border-width: 4px; z-index: 1; } .teams .who.pointed span { background: #ffdc3c; }
    .teams .teamSide { border: 1px dashed #5a5f67; border-radius: 8px; padding: 8px; margin-bottom: 10px; min-height: 58px; }
    .teams .teamSide.over { border-color: #8ab4f8; background: #8ab4f822; }
    .teams .teamSide h2 { font-size: 13px; margin: 0 0 6px; }
    .teams .teamSide.ours h2 { color: #81c995; } .teams .teamSide.theirs h2 { color: #ffa657; }
    .teams .teamPlayer { display: flex; gap: 8px; align-items: center; padding: 4px 8px; margin-bottom: 4px; background: #2a2d32; border: 1px solid #44484f;
      border-radius: 6px; cursor: grab; }
    .teams .teamPlayer .teamPlayerName { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .teams :is(button, select) { background: #2a2d32; color: #e8e8e8; border: 1px solid #5a5f67; border-radius: 6px; padding: 5px 9px; font: inherit; cursor: pointer; }
    .teams .teamPlayer :is(button, select) { padding: 2px 6px; font-size: 12px; }
    .teams .teamsButtons { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-top: 12px; }
    .teams .teamsButtons label { flex: 1; }
    .teams button.main { background: #8ab4f8; border-color: #8ab4f8; color: #10131a; font-weight: 600; }
    @media (max-width: 800px) { .teams .teamsBody { grid-template-columns: 1fr; } }`;
  const SIDES = ["ours", "theirs", "none"];
  const dialog = document.createElement("dialog");
  dialog.className = "teams";
  dialog.setAttribute("aria-label", "Teams");
  // The page's own keys must not act behind it, also when nothing in it has the focus: redrawing takes it from what had it.
  window.addEventListener("keydown", (event) => { if (dialog.open && !dialog.contains(event.target)) event.stopPropagation(); }, { capture: true });
  dialog.addEventListener("keydown", (event) => event.stopPropagation());
  let sheet = null;  // as the server sent it
  let sideOf = new Map();  // by name
  let positions = {};
  let shown = 0;
  let pointed = null;

  function element(tag, className = "", textContent = "") {
    return Object.assign(document.createElement(tag), { className, textContent });
  }

  function button(label, run, className = "") {
    const made = element("button", className, label);
    made.type = "button";
    made.addEventListener("click", run);
    return made;
  }

  function knowsBoth() {
    return dialog.querySelector(".teamsBoth").checked;
  }

  function namesOn(side) {
    return sheet.players.filter((name) => sideOf.get(name) === side);
  }

  function nearSide() {
    // Which team stands near in the picture shown: most of those in it who are on a team say so.
    let ours = 0;
    for (const person of sheet.stills[shown]?.people || []) {
      const side = sideOf.get(person.name);
      if (side === "ours" || side === "theirs") ours += (side === "ours") === (person.side === "near") ? 1 : -1;
    }
    return ours < 0 ? "theirs" : "ours";
  }

  function titleOf(side) {
    if (side === "none") return "Not on a team yet";
    const place = sheet.stills.length ? `, ${side === nearSide() ? "near" : "far"} side in this picture` : "";
    return `${side === "ours" ? "Your team" : "Other team"}${place} (${namesOn(side).length})`;
  }

  function move(name, side) {
    sideOf.set(name, side);
    draw();
  }

  function sayPosition(name, position) {
    if (position) positions[name] = position; else delete positions[name];
    draw();
    dialog.querySelector(`select[aria-label="Position of ${CSS.escape(name)}"]`)?.focus();
  }

  function rowFor(name, follows) {
    const row = element("div", "teamPlayer");
    row.draggable = true;
    row.addEventListener("dragstart", (event) => event.dataTransfer.setData("text/plain", name));
    row.addEventListener("pointerenter", () => { pointed = name; markPointed(); });
    row.addEventListener("pointerleave", () => { pointed = null; markPointed(); });
    const other = sideOf.get(name) === "ours" ? "theirs" : "ours";
    const swap = button("⇄", () => move(name, other));
    swap.title = other === "ours" ? "Move to your team" : "Move to the other team";
    swap.setAttribute("aria-label", `${swap.title}: ${name}`);
    row.append(element("span", "teamPlayerName", name));
    // A position is kept only for someone on a team, and asked only of a team everyone on it can be named.
    if (sideOf.get(name) === "ours" || (sideOf.get(name) === "theirs" && knowsBoth())) row.append(window.playerPositions.select(name, positions[name], follows[name], (position) => sayPosition(name, position)));
    row.append(swap);
    return row;
  }

  function boxOfSide(side) {
    const box = element("div", `teamSide ${side}`);
    const follows = side === "none" ? {} : window.playerPositions.following(namesOn(side), positions);
    box.append(element("h2", "", titleOf(side)), ...namesOn(side).map((name) => rowFor(name, follows)));
    box.addEventListener("dragover", (event) => { event.preventDefault(); box.classList.add("over"); });
    box.addEventListener("dragleave", () => box.classList.remove("over"));
    box.addEventListener("drop", (event) => {
      event.preventDefault();
      const name = event.dataTransfer.getData("text/plain");
      box.classList.remove("over");
      if (sideOf.has(name)) move(name, side);
    });
    box.hidden = (side === "none" || (side === "theirs" && !knowsBoth())) && namesOn(side).length === 0;
    return box;
  }

  function markPointed() {
    for (const box of dialog.querySelectorAll(".who")) box.classList.toggle("pointed", box.dataset.name === pointed);
  }

  function pictureBox({ name, box: [left, top, right, bottom] }) {
    const made = element("div", `who ${sideOf.get(name) || ""}`);
    made.dataset.name = name || "";
    Object.assign(made.style, { left: `${100 * left / PICTURE_WIDTH}%`, top: `${100 * top / PICTURE_HEIGHT}%`,
      width: `${100 * (right - left) / PICTURE_WIDTH}%`, height: `${100 * (bottom - top) / PICTURE_HEIGHT}%` });
    if (name) made.append(element("span", "", name));
    return made;
  }

  function draw() {
    const still = sheet.stills[shown];
    const picture = dialog.querySelector(".teamsPicture");
    if (still) {
      const source = `/api/people/still?t=${still.t}`;
      const image = picture.querySelector("img");
      if (image.getAttribute("src") !== source) image.src = source;
      picture.replaceChildren(image, ...still.people.map(pictureBox));
    }
    dialog.querySelector(".teamsSides").replaceChildren(...SIDES.map(boxOfSide));
    dialog.querySelector(".teamsNext").textContent = `Another picture (${shown + 1} of ${sheet.stills.length})`;
  }

  async function save() {
    const note = dialog.querySelector(".teamsNote");
    const body = { team: namesOn("ours"), opponents: namesOn("theirs"), positions, knows_both: knowsBoth() };
    const response = await fetch("/api/people/team", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).catch(() => null);
    if (!response || !response.ok) { note.textContent = "The teams weren’t saved: try again."; return; }
    await window.savesUnderWay?.();
    dialog.close();
    window.location.reload();  // every step goes by the teams
  }

  function fill() {
    const next = button("", () => { shown = (shown + 1) % sheet.stills.length; draw(); }, "teamsNext");
    next.hidden = sheet.stills.length < 2;
    const picture = element("div", "teamsPicture");
    picture.append(Object.assign(document.createElement("img"), { alt: "Everyone at the start of a rally" }));
    picture.hidden = sheet.stills.length === 0;
    const left = element("div");
    left.append(picture);
    const body = element("div", "teamsBody");
    body.append(left, element("div", "teamsSides"));
    const both = Object.assign(document.createElement("input"), { type: "checkbox", className: "teamsBoth",
      checked: sheet.is_saved && sheet.opponents.length ? sheet.knows_both : sheet.opponents.length >= NEARLY_A_TEAM });
    both.addEventListener("change", draw);
    const label = element("label");
    label.append(both, " I can name everyone on both teams, so no “Other team” button");
    const buttons = element("div", "teamsButtons");
    const keep = button("Save the teams", save, "main");
    buttons.append(next, label, element("span", "teamsNote"), button("Cancel", () => dialog.close()), keep);
    const hint = sheet.players.length === 0 ? "Nobody is named yet: do that in Name everyone first."
      : sheet.is_saved && sheet.opponents.length ? "Drag someone to the other team, or press ⇄."
        : "Sorted by the side each person stands on. Drag anyone who is wrong to the other team, or press ⇄.";
    keep.disabled = sheet.players.length === 0;
    dialog.replaceChildren(element("h1", "", "Teams"), element("p", "", hint), body, buttons);
    draw();
  }

  window.openTeams = async () => {
    for (const video of document.querySelectorAll("video")) video.pause();
    const waiting = element("div", "selfWorkPage");
    dialog.replaceChildren(element("h1", "", "Teams"), waiting, button("Cancel", () => dialog.close()));
    if (!dialog.open) dialog.showModal();
    showWorking(waiting, "Sorting everyone into two teams…");
    const response = await fetch("/api/teams").catch(() => null);
    if (!waiting.isConnected || !dialog.open) return;  // closed, or opened again, meanwhile
    if (!response || !response.ok) {
      showFailed(waiting, "The teams could not be opened.", [["Try again", window.openTeams]]);
      return;
    }
    sheet = await response.json();
    sideOf = new Map(sheet.players.map((name) => [name, sheet.team.includes(name) ? "ours" : sheet.opponents.includes(name) ? "theirs" : "none"]));
    positions = { ...sheet.positions };
    shown = 0;
    fill();
  };
  document.head.append(element("style", "", STYLE));
  document.body.append(dialog);
})();
