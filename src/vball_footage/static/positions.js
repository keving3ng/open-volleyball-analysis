// The position each player plays: the same choices wherever teams are set, and the ones that follow from the rest.
// Six on court are two outsides, two middles, a setter and an opposite, so once only one kind is left, whoever has
// none plays it. Only what a person chose is saved; what follows is shown, and changes when they choose differently.
(() => {
  const CHOICES = [["", "Position"], ["setter", "Setter"], ["outside", "Outside"], ["middle", "Middle"], ["opposite", "Opposite"], ["libero", "Libero"]];
  const ON_COURT = { outside: 2, middle: 2, setter: 1, opposite: 1 };
  const MOST_ON_COURT = 6;
  const TAKES_PLACE_OF = { libero: "middle" };
  const STYLE = "select.positionFollows { font-style: italic; color: #9aa0a6 !important; border-style: dashed !important; }";

  function following(names, said, size = names.length) {
    // By name, for those of `names` with no position said. `size` counts the unnamed among them too.
    if (size > MOST_ON_COURT) return {};
    const left = { ...ON_COURT };
    for (const name of names) if (said[name]) left[TAKES_PLACE_OF[said[name]] || said[name]] -= 1;
    const kinds = Object.keys(left).filter((kind) => left[kind] !== 0);
    if (kinds.length !== 1 || left[kinds[0]] < 0) return {};
    return Object.fromEntries(names.filter((name) => !said[name]).map((name) => [name, kinds[0]]));
  }

  function select(name, said, follows, choose) {
    const made = document.createElement("select");
    made.append(...CHOICES.map(([value, text]) => new Option(text, value)));
    made.value = said || follows || "";
    const isFollowing = !said && Boolean(follows);
    made.classList.toggle("positionFollows", isFollowing);
    made.setAttribute("aria-label", `Position of ${name}`);
    made.title = isFollowing ? "Filled in from the rest of the team. Choose another if it’s wrong." : "";
    made.addEventListener("change", () => choose(made.value));
    return made;
  }

  document.head.append(Object.assign(document.createElement("style"), { textContent: STYLE }));
  window.playerPositions = { following, select };
})();
