// Who's who: one still with everybody in it, so the two teams are named and told apart at a glance.
// Uses the naming page's cards: naming someone in the picture answers the card their clip is on.
(() => {
  const POSITIONS = [["", "Position"], ["setter", "Setter"], ["outside", "Outside"], ["middle", "Middle"], ["opposite", "Opposite"], ["libero", "Libero"]];
  const PICTURE_WIDTH = 1920, PICTURE_HEIGHT = 1080;  // boxes are in these pixels, whatever the video's size
  const panel = document.getElementById("lineup"), picture = document.getElementById("lineupPicture");
  let stills = [];
  let shown = 0;
  let mySide = "near";
  let hasCardToComeBackTo = new URL(window.location.href).searchParams.has("card");  // see cardComeBackTo
  let picked = null;  // the person being named

  const isMine = (person) => person.side === mySide;
  const cardWith = (person) => cards.find((card) => tracksOf(card).includes(person.track));

  function nameOf(person) {
    // The same card may have been named from another picture, or further down the page.
    return person.answered ?? person.name ?? cardWith(person)?.answer?.name ?? null;
  }

  function sideFrom(still) {
    // From whoever is known already; the near side until then.
    let near = 0;
    for (const person of still.people) {
      const isOurs = team.has(nameOf(person)), isTheirs = opponents.has(nameOf(person));
      if (isOurs || isTheirs) near += isOurs === (person.side === "near") ? 1 : -1;
    }
    return near < 0 ? "far" : "near";
  }

  function cardOf(person) {
    // A clip too short for a card is named by itself.
    const alone = () => makeCard({ shirt: null, name: null, pictures: [{ track: person.track, t: stills[shown].t, box: person.box, clips: [person.track], seconds: 0 }] });
    person.card ||= cardWith(person) || alone();
    return person.card;
  }

  function putOnSide(name, isOurs) {
    (isOurs ? opponents : team).delete(name);
    (isOurs ? team : opponents).add(name);
  }

  function boxFor(person, index) {
    const button = Object.assign(document.createElement("button"), { type: "button", className: `person ${isMine(person) ? "ours" : "theirs"}` });
    const [left, top, right, bottom] = person.box;
    button.style.left = `${100 * left / PICTURE_WIDTH}%`;
    button.style.top = `${100 * top / PICTURE_HEIGHT}%`;
    button.style.width = `${100 * (right - left) / PICTURE_WIDTH}%`;
    button.style.height = `${100 * (bottom - top) / PICTURE_HEIGHT}%`;
    button.setAttribute("aria-pressed", String(person === picked));
    button.setAttribute("aria-label", nameOf(person) || `Person ${index + 1}`);
    const label = Object.assign(document.createElement("span"), { textContent: nameOf(person) || index + 1 });
    button.append(label);
    button.addEventListener("click", () => pick(person));
    return button;
  }

  function positionFor(person) {
    const select = document.createElement("select");
    select.setAttribute("aria-label", `Position of ${nameOf(person)}`);
    select.append(...POSITIONS.map(([value, text]) => new Option(text, value)));
    select.value = positions[nameOf(person)] || "";
    select.addEventListener("change", () => {
      if (select.value) positions[nameOf(person)] = select.value; else delete positions[nameOf(person)];
      saveSides();
    });
    return select;
  }

  function rowFor(person, index) {
    const row = Object.assign(document.createElement("div"), { className: "row" });
    row.append(Object.assign(document.createElement("span"), { className: "number", textContent: index + 1 }));
    const input = Object.assign(document.createElement("input"), { maxLength: 60, autocomplete: "off", placeholder: "Name",
      value: nameOf(person) || cardOf(person).name || "", readOnly: Boolean(person.name) });  // named before the page opened: changed on the next step
    input.addEventListener("focus", () => markPicked(person));
    input.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" || event.isComposing) return;
      event.preventDefault();
      nameThem(person, input.value.trim());
    });
    person.input = input;
    row.append(nameBox({}, input, (name) => nameThem(person, name)));
    input.setAttribute("aria-label", `Name of person ${index + 1}`);
    if (nameOf(person)) row.append(positionFor(person));
    return row;
  }

  function markPicked(person) {
    picked = person;
    const closeUp = document.getElementById("lineupCloseUp");
    closeUp.hidden = false;
    closeUp.src = `/api/person_picture?t=${stills[shown].t}&box=${person.box.join(",")}`;
    [...picture.querySelectorAll(".person")].forEach((button, index) => button.setAttribute("aria-pressed", String(stills[shown].people[index] === picked)));
  }

  function pick(person) {
    markPicked(person);
    person.input.focus();
    person.input.select();
  }

  function draw() {
    const { people, t } = stills[shown];
    const source = `/api/people/still?t=${t}`;
    const image = picture.querySelector("img");
    if (image.getAttribute("src") !== source) image.src = source;
    picture.querySelectorAll(".person").forEach((button) => button.remove());
    picture.append(...people.map(boxFor));
    for (const [id, isOurs] of [["lineupOurs", true], ["lineupTheirs", false]]) {
      document.getElementById(id).replaceChildren(...people.map((person, index) => [person, index])
        .filter(([person]) => isMine(person) === isOurs).map(([person, index]) => rowFor(person, index)));
    }
    document.getElementById("lineupSide").textContent = `Your team is on the ${mySide} side. Swap`;
    const keep = document.getElementById("lineupKeep"), unsaid = withoutTeam();
    keep.hidden = unsaid === 0;
    keep.textContent = `These teams are right (${unsaid} not on a team yet)`;
    document.getElementById("lineupNext").hidden = stills.length < 2;
    document.getElementById("lineupNext").textContent = `Another picture (${shown + 1} of ${stills.length})`;
  }

  async function saveSides() {
    drawTeam();
    const isSaved = await saveSheet();
    document.getElementById("lineupNote").textContent = isSaved ? "" : "The teams weren’t saved: try again.";
  }

  async function nameThem(person, name) {
    const { people } = stills[shown];
    const next = people.slice(people.indexOf(person) + 1).find((other) => !nameOf(other));
    if (name) {
      if (person.answered) { team.delete(person.answered); opponents.delete(person.answered); }  // it was the wrong name
      person.answered = name;
      putOnSide(name, isMine(person));
    }
    draw();
    if (next) pick(next);
    if (!name) return;
    const card = cardOf(person);
    card.element.querySelector("input").value = name;
    const isSaved = await saveAnswer(card, { name });
    if (!namesUsed.includes(name)) namesUsed.push(name);
    if (!isSaved) {
      person.answered = null;
      document.getElementById("lineupNote").textContent = `${name} wasn’t saved: try again.`;
      return;
    }
    await saveSides();
  }

  function keepSides() {
    // Everyone named in this picture is on the team they stand with.
    for (const person of stills[shown].people) if (nameOf(person)) putOnSide(nameOf(person), isMine(person));
    draw();
    saveSides();
  }

  function swap() {
    mySide = mySide === "near" ? "far" : "near";
    keepSides();
  }

  function withoutTeam() {
    return stills[shown].people.map(nameOf).filter((name) => name && !team.has(name) && !opponents.has(name)).length;
  }

  function show(index) {
    shown = index;
    mySide = sideFrom(stills[shown]);
    picked = null;
    document.getElementById("lineupCloseUp").hidden = true;
    draw();
    const first = stills[shown].people.find((person) => !nameOf(person));
    if (first && !hasCardToComeBackTo) pick(first);
    hasCardToComeBackTo = false;
  }

  window.showLineup = async () => {
    const response = await fetch("/api/people/stills").catch(() => null);
    const found = response && response.ok ? await response.json().catch(() => null) : null;
    stills = found ? found.stills : [];
    panel.hidden = stills.length === 0;
    if (stills.length) show(0);
  };
  document.getElementById("lineupSide").addEventListener("click", swap);
  document.getElementById("lineupKeep").addEventListener("click", keepSides);
  document.getElementById("lineupNext").addEventListener("click", () => show((shown + 1) % stills.length));
})();
