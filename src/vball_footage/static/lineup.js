// Who's who: one still with everybody in it, so the two teams are named and told apart at a glance.
// Uses the naming page's cards: naming someone in the picture answers the card their clip is on.
(() => {
  const PICTURE_WIDTH = 1920, PICTURE_HEIGHT = 1080;  // boxes are in these pixels, whatever the video's size
  const panel = document.getElementById("lineup"), picture = document.getElementById("lineupPicture");
  const image = picture.querySelector("img"), waiting = document.getElementById("waiting");
  const sideButtons = [...document.querySelectorAll("#lineupSides button")];
  let stills = [];
  let shown = 0;
  let mySide = "near";
  let sideKey = "";
  let hasCardToComeBackTo = new URL(window.location.href).searchParams.has("card");  // see cardComeBackTo
  let picked = null;  // the person being named

  const isMine = (person) => person.side === mySide;
  const cardWith = (person) => cards.find((card) => tracksOf(card).includes(person.track));

  function nameOf(person) {
    // The same card may have been named from another picture, or further down the page.
    return person.answered ?? person.name ?? cardWith(person)?.answer?.name ?? null;
  }

  function guessFor(person) {
    // Who their card looks like, or their clip in this picture: only a guess until Enter.
    return nameOf(person) ? null : cardWith(person)?.name || person.guess || null;
  }

  const isAskedFor = (person) => knowsBoth || isMine(person);
  const needsName = (person) => !nameOf(person) && isAskedFor(person);

  function sideFrom(still) {
    let near = 0, guessedNear = 0;
    for (const person of still.people) {
      const isOurs = team.has(nameOf(person)), isTheirs = opponents.has(nameOf(person));
      if (isOurs || isTheirs) near += isOurs === (person.side === "near") ? 1 : -1;
      if (guessFor(person) && runTeam.length) guessedNear += runTeam.includes(guessFor(person)) === (person.side === "near") ? 1 : -1;
    }
    const bySide = (lean) => lean < 0 ? "far" : "near";
    return near ? bySide(near) : localStorage.getItem(sideKey) || bySide(guessedNear);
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

  function isSomeoneElse(person, name) {
    // Whether another person has this name too. The same person in another picture is on the same card.
    const card = cardOf(person);
    const isAnother = (other) => other.track !== person.track && cardWith(other) !== card;
    return cards.some((other) => other !== card && other.answer?.name === name)
      || stills.some(({ people }) => people.some((other) => isAnother(other) && nameOf(other) === name));
  }

  function takeBack(wrong, right) {
    // It was the wrong name: their position goes with them to the right one.
    team.delete(wrong);
    opponents.delete(wrong);
    if (positions[wrong] && !positions[right]) positions[right] = positions[wrong];
    delete positions[wrong];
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
    button.disabled = !isAskedFor(person);
    if (button.disabled && !nameOf(person)) return button;  // on the other team, which nobody is asked to name
    const label = Object.assign(document.createElement("span"), { textContent: nameOf(person) || (guessFor(person) ? `${guessFor(person)}?` : index + 1) });
    button.classList.toggle("isGuess", Boolean(guessFor(person)));
    button.append(label);
    button.addEventListener("click", () => pick(person));
    return button;
  }

  function sayPosition(person, position) {
    const name = nameOf(person);
    if (position) positions[name] = position; else delete positions[name];
    if (!team.has(name) && !opponents.has(name)) putOnSide(name, isMine(person));  // a position is kept only for someone on a team
    draw();
    person.position.focus();
    saveSides();
  }

  function positionsFollowing(people) {
    // For those on one side of the net in this picture.
    const names = [...new Set(people.map(nameOf).filter(Boolean))];
    return window.playerPositions.following(names, positions, people.length);
  }

  function rowFor(person, index, follows) {
    const row = Object.assign(document.createElement("div"), { className: "row" });
    row.append(Object.assign(document.createElement("span"), { className: "number", textContent: index + 1 }));
    const input = Object.assign(document.createElement("input"), { maxLength: 60, autocomplete: "off", placeholder: "Name",
      value: nameOf(person) || (person.draft ?? guessFor(person) ?? ""), readOnly: Boolean(person.name) });  // named before the page opened: changed on the next step
    const guess = guessFor(person);
    if (guess) input.title = "A guess: press Enter if it's right, or type who it is";
    const showGuess = () => input.classList.toggle("isGuess", guess !== null && input.value === guess);
    showGuess();
    input.addEventListener("input", () => { person.draft = input.value; showGuess(); });  // kept while the other team's boxes are away
    input.addEventListener("focus", () => markPicked(person));
    input.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" || event.isComposing) return;
      event.preventDefault();
      nameThem(person, input.value.trim());
    });
    person.input = input;
    row.append(nameBox({}, input, (name) => nameThem(person, name)));
    input.setAttribute("aria-label", `Name of person ${index + 1}`);
    if (!nameOf(person)) return row;
    person.position = window.playerPositions.select(nameOf(person), positions[nameOf(person)], follows[nameOf(person)], (position) => sayPosition(person, position));
    row.append(person.position);
    return row;
  }

  function markPicked(person) {
    picked = person;
    const closeUp = document.getElementById("lineupCloseUp");
    closeUp.hidden = false;
    closeUp.src = `/api/person_picture?t=${stills[shown].t}&box=${person.box.join(",")}`;
    [...picture.querySelectorAll(".person")].forEach((button, index) => button.setAttribute("aria-pressed", String(stills[shown].people[index] === picked)));
  }

  function forgetPicked() {
    picked = null;
    document.getElementById("lineupCloseUp").hidden = true;
  }

  function pick(person) {
    markPicked(person);
    person.input.focus();
    person.input.select();
  }

  function showPicture(time) {
    // The boxes wait for the picture they belong to.
    const source = `/api/people/still?t=${time}`;
    if (image.getAttribute("src") === source) return;
    picture.classList.add("isLoading");
    if (!panel.classList.contains("isFinding")) showWorking(waiting, "Loading the picture…");
    image.src = source;
  }

  function endPictureWait(hasLoaded) {
    picture.classList.remove("isLoading");
    picture.classList.toggle("hasPicture", hasLoaded);
    if (panel.classList.contains("isFinding")) return;  // who is in it is still being worked out, and the page says so
    if (hasLoaded) waiting.replaceChildren();
    else showFailed(waiting, "The picture could not be loaded.", [["Try again", tryPictureAgain]]);
  }

  function tryPictureAgain() {
    image.removeAttribute("src");
    draw();
  }

  function draw() {
    const { people, t } = stills[shown];
    showPicture(t);
    picture.querySelectorAll(".person").forEach((button) => button.remove());
    picture.append(...people.map(boxFor));
    for (const [id, isOurs] of [["lineupOurs", true], ["lineupTheirs", false]]) {
      const follows = positionsFollowing(people.filter((person) => isMine(person) === isOurs));
      const isShown = isOurs || knowsBoth;
      document.getElementById(id).replaceChildren(...people.map((person, index) => [person, index])
        .filter(([person]) => isShown && isMine(person) === isOurs).map(([person, index]) => rowFor(person, index, follows)));
    }
    drawChoices(people);
    const keep = document.getElementById("lineupKeep"), unsaid = withoutTeam();
    keep.hidden = unsaid === 0;
    keep.textContent = `These teams are right (${unsaid} not on a team yet)`;
    document.getElementById("lineupNext").hidden = stills.length < 2;
    document.getElementById("lineupNext").textContent = `Another picture (${shown + 1} of ${stills.length})`;
  }

  function drawChoices(people) {
    const other = mySide === "near" ? "Far" : "Near", mine = mySide === "near" ? "Near" : "Far";
    document.getElementById("knowsMine").setAttribute("aria-pressed", String(!knowsBoth));
    document.getElementById("knowsBoth").setAttribute("aria-pressed", String(knowsBoth));
    document.getElementById("lineupSides").hidden = knowsBoth;
    for (const button of sideButtons) button.setAttribute("aria-pressed", String(button.dataset.side === mySide));
    document.getElementById("lineupOursTitle").textContent = knowsBoth ? `${mine} side team` : "My team";
    document.getElementById("lineupTheirsTitle").textContent = `${other} side team`;
    document.getElementById("lineupTheirsTitle").hidden = !knowsBoth;
    document.getElementById("cards").classList.toggle("knowsBoth", knowsBoth);
    const strangers = knowsBoth ? [] : strangersIn(people);
    const aside = document.getElementById("lineupAside");
    aside.hidden = strangers.length === 0;
    aside.textContent = `Set aside the ${strangers.length} on the other team`;
  }

  function strangersIn(people) {
    return people.filter((person) => !isMine(person) && !nameOf(person) && !cardWith(person)?.answer && !person.isAside);
  }

  async function asideOthers() {
    const { people } = stills[shown];
    setBusy(true);
    for (const person of strangersIn(people)) {
      if (!await saveAnswer(cardOf(person), { aside: "other_team" })) break;
      person.isAside = true;
    }
    setBusy(false);
    draw();
  }

  function choose(isBoth) {
    knowsBoth = isBoth;
    if (picked && !isAskedFor(picked)) forgetPicked();
    draw();
    saveSides();
  }

  async function saveSides() {
    drawTeam();
    const isSaved = await saveSheet();
    document.getElementById("lineupNote").textContent = isSaved ? "" : "The teams weren’t saved: try again.";
  }

  async function nameThem(person, typed) {
    const name = typed && spelled(typed);
    const { people } = stills[shown];
    const next = people.slice(people.indexOf(person) + 1).find(needsName);
    if (name) {
      if (person.answered && person.answered !== name && !isSomeoneElse(person, person.answered)) takeBack(person.answered, name);
      person.answered = name;
      putOnSide(name, isMine(person));
    }
    const isTakenOff = !name && Boolean(person.answered) && person.input.value === "";
    if (isTakenOff) {
      team.delete(person.answered);
      opponents.delete(person.answered);
      delete positions[person.answered];
      person.answered = null;
      person.draft = "";
    }
    draw();
    if (next) pick(next);
    if (isTakenOff) {
      const card = cardOf(person);
      card.element.querySelector("input").value = "";
      if (!await saveAnswer(card, {})) return;
      draw();
      await saveSides();
      return;
    }
    if (!name) return;
    const card = cardOf(person);
    card.element.querySelector("input").value = name;
    const isSaved = await saveAnswer(card, card.isFromOtherGames ? { name, pictured: [person.track] } : { name });  // only the picture they were seen in counts as checked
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

  function putMyTeamOn(side) {
    mySide = side;
    localStorage.setItem(sideKey, side);
    if (picked && !isAskedFor(picked)) forgetPicked();
    keepSides();
  }

  function withoutTeam() {
    return stills[shown].people.map(nameOf).filter((name) => name && !team.has(name) && !opponents.has(name)).length;
  }

  function show(index) {
    shown = index;
    mySide = sideFrom(stills[shown]);
    forgetPicked();
    draw();
    const first = stills[shown].people.find(needsName), isNaming = Boolean(first) && !hasCardToComeBackTo;
    if (isNaming) pick(first);
    hasCardToComeBackTo = false;
    return isNaming;
  }

  window.hasLineup = () => stills.length > 0;

  window.waitForLineup = () => {
    panel.hidden = false;
    panel.classList.remove("noPicture");
    panel.classList.add("isFinding");
  };

  // Null when they could not be read. The first picture shows as soon as it is known, while the names are still on their way.
  window.readLineup = async () => {
    const response = await fetch("/api/people/stills").catch(() => null);
    const found = response && response.ok ? await response.json().catch(() => null) : null;
    if (found?.stills.length && panel.classList.contains("isFinding")) showPicture(found.stills[0].t);
    return found && found.stills;
  };

  // Whether someone in the picture is ready to be named, with their box in focus.
  window.showLineup = (found, video) => {
    sideKey = `my-team-side:${video}`;
    stills = found || [];
    panel.classList.remove("isFinding");
    panel.hidden = found !== null && !stills.length;
    panel.classList.toggle("noPicture", found === null);
    if (found === null) showFailed(waiting, "The picture of everyone could not be loaded.", [["Try again", () => findAgain(video)]]);
    if (!stills.length) return false;
    const isNaming = show(0);
    if (picture.classList.contains("isLoading")) showWorking(waiting, "Loading the picture…");
    else if (!picture.classList.contains("hasPicture")) endPictureWait(false);
    return isNaming;
  };

  async function findAgain(video) {
    window.waitForLineup();
    showWorking(waiting, "Finding everyone…");
    const found = await window.readLineup();
    waiting.replaceChildren();
    window.showLineup(found, video);
    drawTeam();  // the list of names goes by who can be named, now that it can be said
  }

  image.addEventListener("load", () => endPictureWait(true));
  image.addEventListener("error", () => endPictureWait(false));
  document.getElementById("knowsMine").addEventListener("click", () => choose(false));
  document.getElementById("knowsBoth").addEventListener("click", () => choose(true));
  for (const button of sideButtons) button.addEventListener("click", () => putMyTeamOn(button.dataset.side));
  document.getElementById("lineupAside").addEventListener("click", asideOthers);
  document.getElementById("lineupKeep").addEventListener("click", keepSides);
  document.getElementById("lineupNext").addEventListener("click", () => show((shown + 1) % stills.length));
})();
