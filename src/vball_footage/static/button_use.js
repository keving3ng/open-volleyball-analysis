// Counts which buttons and shortcuts get used, and for how long each was on screen. Only added to pages when
// OPEN_VOLLEYBALL_COUNT_BUTTONS is set. Nothing a person typed, and no button's wording, is ever sent: a control is
// known by its id, its place, or one of the fixed words below.
(() => {
	const SAMPLE_MS = 2000;
	const SEND_MS = 30000;
	const IDLE_MS = 60000; // with nothing pressed and no video playing, nobody is looking
	const CONTROLS =
		"button, summary, select, input[type=checkbox], input[type=radio]";
	const FIXED_WORDS = [
		"Split",
		"Other team",
		"Not playing",
		"Cancel",
		"Reload",
		"Try again",
		"Teams",
		"⇄",
		"Leave the line",
		"Back to the names",
		"Come back to this video",
		"Find players",
		"Save the teams",
		"Go to the next clip",
		"Nothing to trim",
		"Export the video",
	];
	const DRAGGED = ".handle, .trimHandle, .marker"; // pressed and dragged, so counted as they are pressed
	const PLAYER_LISTS = "#choices, #theirChoices";
	const PAGES = {
		"/": "library",
		"/edit": "editor",
		"/people": "names",
		"/rallies": "rallies",
		"/check": "check",
		"/stats": "stats",
	};
	const KEY_NAMES = {
		" ": "space",
		"⌫": "backspace",
		delete: "backspace",
		"↵": "enter",
		esc: "escape",
		"←": "arrowleft",
		"→": "arrowright",
		"↑": "arrowup",
		"↓": "arrowdown",
	};

	const send = window.fetch.bind(window); // before guide.js wraps it, which is for saves of one video
	let counts = new Map();
	const seenHere = new Set();
	let lastActive = Date.now();

	function stepHere() {
		return (
			new URLSearchParams(window.location.search).get("step") ||
			PAGES[window.location.pathname] ||
			"other"
		);
	}

	function nameOf(control) {
		if (control.closest(PLAYER_LISTS)) return "a player's button";
		if (control.classList.contains("marker"))
			return "a touch on the timeline (press or drag)";
		if (control.dataset.how) return `ending: ${control.dataset.how}`;
		if (control.id) return `#${control.id}`;
		const words = [...control.childNodes]
			.filter((node) => node.nodeName !== "KBD")
			.map((node) => node.textContent)
			.join("")
			.trim();
		const place = control.parentElement?.closest("[id], [class]");
		const where = place
			? place.id
				? `#${place.id}`
				: `.${place.classList[0]}`
			: "page";
		if (FIXED_WORDS.includes(words)) return `${words} (in ${where})`;
		if (words.startsWith("Next: ")) return "Next step (top bar)";
		if (words.startsWith("Start: ")) return "Start step (top bar)";
		return `${control.tagName.toLowerCase()} in ${where}`;
	}

	function add(name, what, amount = 1, step = stepHere()) {
		const key = `${step}\n${name}`;
		const entry = counts.get(key) || {
			step,
			control: name,
			clicks: 0,
			keys: 0,
			visits: 0,
			seconds: 0,
		};
		entry[what] += amount;
		counts.set(key, entry);
	}

	function isShown(element) {
		return (
			!element.disabled &&
			element.checkVisibility({
				visibilityProperty: true,
				opacityProperty: true,
			})
		);
	}

	function noteShown(name, step) {
		if (seenHere.has(`${step}\n${name}`)) return;
		seenHere.add(`${step}\n${name}`);
		add(name, "visits", 1, step);
	}

	function used(name, what) {
		const step = stepHere();
		noteShown(name, step);
		add(name, what, 1, step);
	}

	// A click made by the page's own code is not a person's. One with no mouse button is Enter or Space on a button.
	window.addEventListener(
		"click",
		(event) => {
			const control = event.isTrusted && event.target.closest?.(CONTROLS);
			if (!control) return;
			lastActive = Date.now();
			used(nameOf(control), event.detail === 0 ? "keys" : "clicks");
		},
		true,
	);

	function keyOfBadge(badge) {
		const text = badge.textContent
			.trim()
			.toLowerCase()
			.replace(/^⇧\s*/, "shift+");
		return KEY_NAMES[text] || text;
	}

	function pressed(event) {
		const code = { Comma: ",", Period: "." }[event.code];
		const plain = code || event.key.toLowerCase();
		const key = KEY_NAMES[plain] || plain;
		return event.shiftKey && (code || /^[a-z]$/.test(key))
			? `shift+${key}`
			: key;
	}

	function buttonFor(key) {
		const dialog = document.querySelector("dialog[open]");
		const buttons = [
			...(dialog || document).querySelectorAll("button, label"),
		].filter(
			(button) =>
				isShown(button) &&
				[...button.querySelectorAll("kbd")].some(
					(badge) => keyOfBadge(badge) === key,
				),
		);
		return (
			buttons.find((button) => !button.closest(".waiting")) ||
			buttons[0] ||
			(key === "space" ? document.getElementById("play") : null)
		);
	}

	window.addEventListener(
		"keydown",
		(event) => {
			lastActive = Date.now();
			const isTyping = event.target.matches?.(
				"textarea, select, [contenteditable], input:not([type=checkbox]):not([type=radio])",
			);
			if (
				isTyping ||
				event.repeat ||
				["Shift", "Control", "Meta", "Alt"].includes(event.key)
			)
				return;
			const isUndo =
				(event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "z";
			if (!isUndo && (event.metaKey || event.ctrlKey || event.altKey)) return;
			const key = pressed(event);
			const button = isUndo ? null : buttonFor(key);
			const inDialog = Boolean(document.querySelector("dialog[open]"));
			const name = button
				? nameOf(button.closest("button") || button)
				: `key ${isUndo ? "⌘Z" : key}`;
			const step = stepHere();
			// Only keys the page did something with: most say so by stopping the browser's own action.
			setTimeout(() => {
				if (!event.defaultPrevented && !(button && inDialog)) return;
				noteShown(name, step);
				add(name, "keys", 1, step);
			}, 0);
		},
		true,
	);
	window.addEventListener(
		"pointerdown",
		(event) => {
			lastActive = Date.now();
			const dragged =
				event.isTrusted &&
				event.button === 0 &&
				event.target.closest?.(DRAGGED);
			if (dragged) used(nameOf(dragged), "clicks");
		},
		true,
	);

	function sample() {
		const isPlaying = [...document.querySelectorAll("video")].some(
			(video) => !video.paused,
		);
		if (
			document.visibilityState !== "visible" ||
			(!isPlaying && Date.now() - lastActive > IDLE_MS)
		)
			return;
		const step = stepHere();
		const shown = new Set(
			[...document.querySelectorAll(`${CONTROLS}, ${DRAGGED}`)]
				.filter(isShown)
				.map(nameOf),
		);
		for (const name of shown) {
			noteShown(name, step);
			add(name, "seconds", SAMPLE_MS / 1000, step);
		}
	}

	function flush() {
		if (!counts.size) return;
		const body = JSON.stringify({ counts: [...counts.values()] });
		counts = new Map();
		// Lost counts don't matter, and nothing about this may get in the way of labelling.
		send("/api/button_use", {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body,
			keepalive: true,
		}).catch(() => {});
	}

	setInterval(sample, SAMPLE_MS);
	setInterval(flush, SEND_MS);
	window.addEventListener("pagehide", flush);
	window.addEventListener("DOMContentLoaded", () => {
		if (window.location.pathname !== "/") return;
		const link = Object.assign(document.createElement("a"), {
			href: "/buttons",
			textContent: "Button use",
		});
		link.style.cssText =
			"position: fixed; left: 12px; bottom: 8px; color: #8ab4f8; font: 13px system-ui, sans-serif;";
		document.body.append(link);
	});
})();
