// One look, on every page, for what the app does by itself while someone waits: what it is doing, or that it failed.
//   showWorking(place, says, { detail, actions })  instead of what is in `place`
//   showFailed(place, says, actions)               the same, once it hasn't worked
// Each action is a label and what pressing it does. Putting anything else in `place` ends it. A short wait shows nothing.
(() => {
  const STYLE = `
    .selfWork { display: inline-flex; gap: 10px; align-items: center; animation: selfWorkShows 0.2s 0.3s both; }
    .selfWork .selfWorkTurns { flex: none; box-sizing: border-box; width: 18px; height: 18px; border: 3px solid #5a5f67; border-top-color: #8ab4f8;
      border-radius: 50%; animation: selfWorkTurns 1s linear infinite; }
    .selfWork .selfWorkDetail { display: block; margin-top: 2px; color: #bdc1c6; font-size: 13px; font-weight: 400; }
    .selfWork.hasFailed { animation: none; color: #ffb74d; }
    .selfWork.hasFailed .selfWorkTurns { display: none; }
    .selfWork button { flex: none; background: #2a2d32; color: #e8e8e8; border: 1px solid #5a5f67; border-radius: 6px; padding: 5px 10px;
      font: 13px system-ui, sans-serif; cursor: pointer; }
    .selfWork button:hover { border-color: #8ab4f8; }
    .selfWorkPage { box-sizing: border-box; width: 100%; display: flex; justify-content: center; padding: 12vh 16px; font-size: 16px; }
    .selfWorkPage:empty { display: none; }
    @keyframes selfWorkShows { from { opacity: 0; } }
    @keyframes selfWorkTurns { to { transform: rotate(1turn); } }
    @media (prefers-reduced-motion: reduce) { .selfWork .selfWorkTurns { animation-duration: 4s; } }`;

  function part(tag, className, textContent) {
    return Object.assign(document.createElement(tag), { className, textContent });
  }

  function actionButton([label, act]) {
    const button = Object.assign(part("button", "", label), { type: "button" });
    button.addEventListener("click", () => { button.blur(); act(); });
    return button;
  }

  function show(place, says, { detail = "", actions = [], hasFailed = false }) {
    const words = part("span", "", "");
    words.append(part("span", "selfWorkSays", says));
    if (detail) words.append(part("span", "selfWorkDetail", detail));
    const made = part("span", `selfWork${hasFailed ? " hasFailed" : ""}`, "");
    made.setAttribute("role", "status");
    made.append(part("span", "selfWorkTurns", ""), words, ...actions.map(actionButton));
    place.replaceChildren(made);
  }

  window.showWorking = (place, says, { detail = "", actions = [] } = {}) => {
    // Only the words change while it goes on, so it doesn't fade in again with each.
    const shown = place.querySelector(":scope > .selfWork:not(.hasFailed) .selfWorkSays");
    if (shown && !detail && !actions.length) shown.textContent = says;
    else show(place, says, { detail, actions });
  };
  window.showFailed = (place, says, actions = []) => show(place, says, { actions, hasFailed: true });

  document.head.append(Object.assign(document.createElement("style"), { textContent: STYLE }));
})();
