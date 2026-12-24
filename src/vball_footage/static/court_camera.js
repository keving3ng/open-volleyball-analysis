// Where the camera must stand for a real volleyball court to show up where it was marked in the picture.
// Places are in metres: across from the left sideline, along from the near end line, and up from the floor.
// The picture is FRAME_W x FRAME_H pixels. Nothing here knows about the page.
const CourtCamera = (() => {
  const FRAME_W = 1920, FRAME_H = 1080;
  const COURT = { width: 9, length: 18, attack: 3 };
  const POST_SIDES = ["left", "right"];
  // How closely a mark shows where a real court would have it. Nets sag and lean, and people and pads hide the feet.
  const PIN_PIXELS = { floor: 3, net: 6, tape: 6, foot: 12 };
  const NEAREST = 0.05;  // metres in front of the camera: anything closer has no place in the picture
  const RAD = Math.PI / 180;

  // What is worked out, and what each is usually like, so that a few marks are already enough for a sensible court.
  const USUAL = [
    { name: "focal", mean: Math.log(1640), spread: 0.2 },  // a phone's main camera, in pixels, as its logarithm
    { name: "yaw", mean: 0, spread: 40 * RAD },
    { name: "pitch", mean: 0, spread: 15 * RAD },
    { name: "roll", mean: 0, spread: 2.5 * RAD },
    { name: "across", mean: 4.5, spread: 4 },
    { name: "along", mean: -3, spread: 3 },
    { name: "up", mean: Math.log(1.6), spread: 0.35 },  // its height, as a logarithm: never at the floor
    { name: "net", mean: 2.35, spread: 0.06 },
    { name: "left", mean: 0.8, spread: 0.3 },  // how far each net post stands outside its sideline
    { name: "right", mean: 0.8, spread: 0.3 },
    { name: "leftTape", mean: 0, spread: 0.15 },  // how far outside its sideline a click on the net above it is
    { name: "rightTape", mean: 0, spread: 0.15 },
  ];
  const INDEX = Object.fromEntries(USUAL.map(({ name }, index) => [name, index]));

  function floorPlaces({ width, length, attack }) {
    const rows = { near: 0, "near 3 m": length / 2 - attack, centre: length / 2, "far 3 m": length / 2 + attack, far: length };
    return Object.fromEntries(Object.entries(rows).flatMap(([row, along]) =>
      [[`${row} left`, [0, along, 0]], [`${row} right`, [width, along, 0]]]));
  }

  function placeOf(name, camera, court) {
    const [what, side] = [name.slice(0, name.lastIndexOf(" ")), name.slice(name.lastIndexOf(" ") + 1)];
    if (what === "net" || what === "foot") {
      const across = side === "left" ? -camera[INDEX.left] : court.width + camera[INDEX.right];
      return [across, court.length / 2, what === "net" ? camera[INDEX.net] : 0];
    }
    if (what === "tape") {
      const across = side === "left" ? -camera[INDEX.leftTape] : court.width + camera[INDEX.rightTape];
      return [across, court.length / 2, camera[INDEX.net]];
    }
    return floorPlaces(court)[name];
  }

  function seen(camera, [across, along, up]) {
    // The place from the camera: to its right, below it, and in front of it.
    const x = across - camera[INDEX.across], y = along - camera[INDEX.along], z = up - Math.exp(camera[INDEX.up]);
    const [cy, sy] = [Math.cos(camera[INDEX.yaw]), Math.sin(camera[INDEX.yaw])];
    const [cp, sp] = [Math.cos(camera[INDEX.pitch]), Math.sin(camera[INDEX.pitch])];
    const [cr, sr] = [Math.cos(camera[INDEX.roll]), Math.sin(camera[INDEX.roll])];
    const right = cy * x - sy * y, ahead = sy * x + cy * y;
    const down = -(cp * z - sp * ahead), front = cp * ahead + sp * z;
    return [cr * right + sr * down, -sr * right + cr * down, front];
  }

  function project(camera, place) {
    const [right, down, front] = seen(camera, place);
    if (front < NEAREST) return null;
    const focal = Math.exp(camera[INDEX.focal]);
    return [FRAME_W / 2 + focal * right / front, FRAME_H / 2 + focal * down / front];
  }

  function segment(camera, from, to) {
    // The part of a line in front of the camera, as two points in the picture, or null.
    const [first, second] = [seen(camera, from)[2], seen(camera, to)[2]];
    const inFront = NEAREST * 2;
    if (first < inFront && second < inFront) return null;
    const cut = (kept, lost, share) => kept.map((value, index) => value + (lost[index] - value) * share);
    const start = first < inFront ? cut(to, from, (second - inFront) / (second - first)) : from;
    const end = second < inFront ? cut(from, to, (first - inFront) / (first - second)) : to;
    return [project(camera, start), project(camera, end)];
  }

  const FAR_OFF = 3000;  // pixels: what a mark counts as when its place is behind the camera

  function lineMiss([x, y], ends) {
    if (!ends) return FAR_OFF;
    const [[x1, y1], [x2, y2]] = ends;
    const length = Math.hypot(x2 - x1, y2 - y1) || 1;
    return ((x - x1) * (y2 - y1) - (y - y1) * (x2 - x1)) / length;
  }

  function missesOf(pin, camera, court) {
    // How far a mark is from where this camera shows it: across and down for a place, sideways for a line.
    if (pin.line) return [lineMiss(pin.point, segment(camera, ...pin.line.map((name) => placeOf(name, camera, court))))];
    const point = project(camera, placeOf(pin.place, camera, court));
    return point ? [point[0] - pin.point[0], point[1] - pin.point[1]] : [FAR_OFF, FAR_OFF];
  }

  function kindOf(pin) {
    const kind = pin.place?.split(" ")[0];
    return kind in PIN_PIXELS ? kind : "floor";
  }

  function residuals(camera, pins, court, usual) {
    const marks = pins.flatMap((pin) => missesOf(pin, camera, court).map((miss) => miss / PIN_PIXELS[kindOf(pin)]));
    return [...marks, ...usual.map(({ mean, spread }, index) => (camera[index] - mean) / spread)];
  }

  const cost = (values) => values.reduce((sum, value) => sum + value * value, 0);

  function solveLinear(matrix, vector) {
    // Gaussian elimination with pivoting; the matrix is small and positive definite.
    const rows = matrix.map((row, index) => [...row, vector[index]]);
    const size = rows.length;
    for (let column = 0; column < size; column++) {
      let pivot = column;
      for (let row = column + 1; row < size; row++) if (Math.abs(rows[row][column]) > Math.abs(rows[pivot][column])) pivot = row;
      [rows[column], rows[pivot]] = [rows[pivot], rows[column]];
      for (let row = column + 1; row < size; row++) {
        const share = rows[row][column] / rows[column][column];
        for (let each = column; each <= size; each++) rows[row][each] -= share * rows[column][each];
      }
    }
    const answer = Array(size).fill(0);
    for (let row = size - 1; row >= 0; row--) {
      const known = answer.reduce((sum, value, index) => sum + (index > row ? rows[row][index] * value : 0), 0);
      answer[row] = (rows[row][size] - known) / rows[row][row];
    }
    return answer;
  }

  const NUDGE = 1e-5;

  function step(numbers, values, missesFor, damping) {
    const slopes = numbers.map((value, index) => {
      const nudged = missesFor(numbers.with(index, value + NUDGE));
      return nudged.map((after, row) => (after - values[row]) / NUDGE);
    });
    const normal = slopes.map((first, i) => slopes.map((second, j) => {
      const sum = first.reduce((total, value, row) => total + value * second[row], 0);
      return i === j ? sum * (1 + damping) + 1e-12 : sum;
    }));
    const downhill = slopes.map((slope) => -slope.reduce((total, value, row) => total + value * values[row], 0));
    const move = solveLinear(normal, downhill);
    return numbers.map((value, index) => value + move[index]);
  }

  function minimise(start, missesFor, rounds) {
    // Levenberg-Marquardt: big careful steps while they help, smaller ones when they don't.
    let numbers = start, values = missesFor(start), damping = 1e-2;
    for (let round = 0; round < rounds && damping < 1e8; round++) {
      const next = step(numbers, values, missesFor, damping);
      const after = missesFor(next);
      const better = cost(values) - cost(after);
      if (better > 0) { numbers = next; values = after; damping = Math.max(1e-9, damping / 5); } else damping *= 6;
      if (better > 0 && better < 1e-7 * cost(values)) break;
    }
    return { numbers, cost: cost(values) };
  }

  const START_YAWS = [-35, 0, 35], START_ACROSS = [-1, 4.5, 10], START_UP = [1.5, 3.5];

  function solve(pins, { court = COURT, netHeight = null, from = null, isUsable = () => true } = {}) {
    // The camera that best explains the marks, of those that give a usable court: few marks can also be explained by one
    // on the other side of the net. From the last one while dragging; from many places otherwise.
    const usual = USUAL.map((each) => (each.name === "net" && netHeight ? { ...each, mean: netHeight, spread: 0.005 } : each));
    const search = (start, rounds) => minimise(start, (camera) => residuals(camera, pins, court, usual), rounds);
    if (from) return search(from, 25);
    const starts = START_YAWS.flatMap((yaw) => START_ACROSS.flatMap((across) => START_UP.map((up) => usual.map(({ name, mean }) => {
      if (name === "yaw") return yaw * RAD;
      if (name === "across") return across;
      return name === "up" ? Math.log(up) : mean;
    }))));
    const found = starts.map((start) => search(start, 60)).sort((first, second) => first.cost - second.cost);
    return found.find(({ numbers }) => isUsable(numbers)) || found[0];
  }

  // ---- The floor by itself: a 3 x 3 matrix from metres on the floor to the picture. A real court isn't always the
  // size, or the net where, the rules say, so the floor may leave the camera's court a little to meet its own marks.
  const FLOOR_PULL = { newest: 0.5, marks: 2, usual: 25, places: 6 };  // pixels off the newest mark, off the others, off the start, and how many marks the start counts as
  const MAX_CORNER = [FRAME_W * 5.9, FRAME_H * 5.9];  // court.py allows corners a little further off than this
  const FLOOR_STEPS = 6;

  function through(matrix, [across, along]) {
    const [x, y, front] = matrix.map((row) => row[0] * across + row[1] * along + row[2]);
    return front > 1e-6 ? [x / front, y / front] : null;
  }

  function floorOfCamera(camera) {
    // The columns are where one metre across, one metre along, and the near left corner go.
    const focal = Math.exp(camera[INDEX.focal]);
    const rows = (place) => {
      const [right, down, front] = seen(camera, place);
      return [focal * right + FRAME_W / 2 * front, focal * down + FRAME_H / 2 * front, front];
    };
    const [origin, across, along] = [[0, 0, 0], [1, 0, 0], [0, 1, 0]].map(rows);
    return [0, 1, 2].map((row) => [across[row] - origin[row], along[row] - origin[row], origin[row]]);
  }

  function shifted(floor, e) {
    // The floor's picture moved by a small projective change, in units near one for a change of a whole picture.
    const [w, h] = [FRAME_W / 2, FRAME_H / 2];
    return floor[0].map((_, column) => {
      const front = floor[2][column], x = floor[0][column] / w - front, y = floor[1][column] / h - front;
      const after = front + e[6] * x + e[7] * y;
      return [w * (x + e[0] * x + e[1] * y + e[2] * front + after), h * (y + e[3] * x + e[4] * y + e[5] * front + after), after];
    }).reduce((rows, column) => rows.map((row, index) => [...row, column[index]]), [[], [], []]);
  }

  function floorPins(pins) {
    return pins.filter((pin) => kindOf(pin) === "floor");
  }

  function floorMiss(pin, floor, places) {
    if (!pin.line) {
      const point = through(floor, places[pin.place]);
      return point ? [point[0] - pin.point[0], point[1] - pin.point[1]] : [FAR_OFF, FAR_OFF];
    }
    // The line through its two ends holds even when one of them is behind the camera.
    const [a, b] = pin.line.map((name) => floor.map((row) => row[0] * places[name][0] + row[1] * places[name][1] + row[2]));
    const line = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
    return [(line[0] * pin.point[0] + line[1] * pin.point[1] + line[2]) / Math.hypot(line[0], line[1])];
  }

  const CORNERS = ["near left", "near right", "far right", "far left"];

  function cornerExcess(floor, places) {
    // How far each corner is past what can be saved: it must be in front of the camera and not absurdly far off.
    return CORNERS.flatMap((name) => {
      const [x, y, front] = floor.map((row) => row[0] * places[name][0] + row[1] * places[name][1] + row[2]);
      const scale = Math.abs(floor[2][1]) * 18 || 1;
      return [[x, MAX_CORNER[0]], [y, MAX_CORNER[1]]].map(([value, most]) => Math.max(0, Math.abs(value) / most - front) / scale * 3000);
    });
  }

  function fitFloor(start, pins, court = COURT, newestPull = FLOOR_PULL.newest) {
    // The floor nearest the start that puts the marks where they were put.
    const places = floorPlaces(court), marks = floorPins(pins);
    const grid = [];
    for (let i = 0; i <= FLOOR_STEPS; i++) for (let j = 0; j <= 2 * FLOOR_STEPS; j++) {
      const place = [court.width * i / FLOOR_STEPS, court.length * j / (2 * FLOOR_STEPS)];
      const point = through(start, place);
      if (point && point[0] >= 0 && point[0] <= FRAME_W && point[1] >= 0 && point[1] <= FRAME_H) grid.push({ place, point });
    }
    const slack = FLOOR_PULL.usual * Math.sqrt(grid.length / FLOOR_PULL.places);
    const missesFor = (change) => {
      const floor = shifted(start, change);
      const near = grid.flatMap(({ place, point }) => {
        const now = through(floor, place) || [FAR_OFF, FAR_OFF];
        return [(now[0] - point[0]) / slack, (now[1] - point[1]) / slack];
      });
      return [...marks.flatMap((pin) => floorMiss(pin, floor, places).map((miss) => miss / (pin === marks.at(-1) ? newestPull : FLOOR_PULL.marks))), ...near, ...cornerExcess(floor, places)];
    };
    return shifted(start, minimise(Array(8).fill(0), missesFor, 30).numbers);
  }

  function cornersOf(floor, court = COURT) {
    const places = floorPlaces(court);
    return CORNERS.map((name) => through(floor, places[name]));
  }

  function fitFloorEvenly(start, pins, court = COURT) {
    return fitFloor(start, pins, court, FLOOR_PULL.marks);
  }

  return { floorOfCamera, fitFloor, fitFloorEvenly, cornersOf, through, floorMiss, FRAME_W, FRAME_H, COURT, POST_SIDES, INDEX, floorPlaces, placeOf, project, segment, missesOf, solve };
})();
if (typeof module !== "undefined") module.exports = CourtCamera;
