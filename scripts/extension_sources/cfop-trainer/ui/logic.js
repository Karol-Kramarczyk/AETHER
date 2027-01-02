// Pure logic of the trainer: no DOM and no messages, so it can be tested on its own (CfopTrainer.test.tsx).
const CubeLogic = (() => {
  const FACES = ["U", "D", "R", "L", "F", "B"];
  // Axis of a turn, the layers it moves (as seen on that axis) and its direction: 1 = clockwise from the positive side.
  const only = (value) => (at) => at === value;
  const TURNS = {
    R: [0, only(1), 1], L: [0, only(-1), -1], U: [1, only(1), 1], D: [1, only(-1), -1], F: [2, only(1), 1], B: [2, only(-1), -1],
    r: [0, (at) => at >= 0, 1], l: [0, (at) => at <= 0, -1], u: [1, (at) => at >= 0, 1], d: [1, (at) => at <= 0, -1],
    f: [2, (at) => at >= 0, 1], b: [2, (at) => at <= 0, -1],
    M: [0, only(0), -1], E: [1, only(0), -1], S: [2, only(0), 1], x: [0, () => true, 1], y: [1, () => true, 1], z: [2, () => true, 1],
  };

  /** 20 random turns: never the same face twice in a row, and never a face again after only its opposite (R L R'). */
  function scramble(length = 20, random = Math.random) {
    const moves = [];
    while (moves.length < length) {
      const face = FACES[Math.floor(random() * 6)];
      let blocked = false;
      for (let at = moves.length - 1; at >= 0 && TURNS[moves[at][0]][0] === TURNS[face][0]; at -= 1) {
        blocked ||= moves[at][0] === face;
      }
      if (!blocked) moves.push(face + ["", "'", "2"][Math.floor(random() * 3)]);
    }
    return moves.join(" ");
  }

  // Where each sticker of the net is: position and outward side, for rows read from top left.
  const NET = {
    U: (r, c) => [[c - 1, 1, r - 1], [0, 1, 0]], D: (r, c) => [[c - 1, -1, 1 - r], [0, -1, 0]],
    F: (r, c) => [[c - 1, 1 - r, 1], [0, 0, 1]], B: (r, c) => [[1 - c, 1 - r, -1], [0, 0, -1]],
    R: (r, c) => [[1, 1 - r, 1 - c], [1, 0, 0]], L: (r, c) => [[-1, 1 - r, c - 1], [-1, 0, 0]],
  };
  const key = (at, side) => at.join() + "|" + side.join();
  const turned = ([...v], axis, direction) => {
    const b = (axis + 1) % 3, c = (axis + 2) % 3;
    [v[b], v[c]] = [direction * v[c] || 0, -direction * v[b] || 0];
    return v;
  };

  /** Colours of a solved cube after the scramble: { U: ["U", "F", …9], R: …, … }. */
  function net(text) {
    let stickers = FACES.flatMap((face) =>
      Array.from({ length: 9 }, (_, i) => [...NET[face](Math.floor(i / 3), i % 3), face]));
    for (const move of text.split(/\s+/).filter(Boolean)) {
      const wide = move[1] === "w";
      const [axis, layer, direction] = TURNS[wide ? move[0].toLowerCase() : move[0]];
      const times = move.includes("2") ? 2 : move.includes("'") ? 3 : 1;
      for (let i = 0; i < times; i += 1) {
        stickers = stickers.map((s) => (layer(s[0][axis]) ? [turned(s[0], axis, direction), turned(s[1], axis, direction), s[2]] : s));
      }
    }
    const found = new Map(stickers.map(([at, side, face]) => [key(at, side), face]));
    return Object.fromEntries(FACES.map((face) => [face, Array.from({ length: 9 }, (_, i) => found.get(key(...NET[face](Math.floor(i / 3), i % 3))))]));
  }

  /** Milliseconds as on a cubing timer: cut, not rounded, to hundredths. */
  function clock(ms) {
    const total = Math.max(0, Math.floor(ms / 10));
    const minutes = Math.floor(total / 6000);
    const rest = ((total % 6000) / 100).toFixed(2);
    return minutes ? `${minutes}:${rest.padStart(5, "0")}` : rest;
  }

  const STEPS = [10, 20, 50, 100, 200, 500, 1000, 2000, 3000, 6000, 12000, 30000, 60000, 120000];
  const CHART = 50;
  /**
   * Where everything on the progress chart goes. `solves` are newest first, with `value` in centiseconds or null for a DNF.
   * The line breaks at a DNF, which is marked at the top. Null when there is no line to draw yet.
   */
  function chart(solves, average, width, height) {
    const shown = solves.slice(0, CHART).reverse();
    const times = shown.map((solve) => solve.value).filter((value) => value !== null);
    if (shown.length < 2 || !times.length) return null;
    const all = average === null ? times : [...times, average];
    const min = Math.min(...all), max = Math.max(...all);
    const step = STEPS.find((size) => (max - min) / size <= 3) || STEPS.at(-1);
    const low = Math.floor(min / step) * step, high = Math.max(Math.ceil(max / step) * step, low + step);
    const area = { left: 46, right: width - 12, top: 22, bottom: height - 38 };
    const y = (value) => area.bottom - ((value - low) / (high - low)) * (area.bottom - area.top);
    const points = shown.map((solve, i) => ({
      solve, x: area.left + (i / (shown.length - 1)) * (area.right - area.left), y: solve.value === null ? 10 : y(solve.value),
    }));
    const lines = [[]];
    for (const point of points) {
      if (point.solve.value === null) lines.push([]);
      else lines.at(-1).push(point);
    }
    const fastest = Math.min(...times);
    return {
      area, points, lines: lines.filter((line) => line.length), dnfs: points.filter((point) => point.solve.value === null),
      best: points.find((point) => point.solve.value === fastest), average: average === null ? null : y(average),
      ticks: Array.from({ length: Math.round((high - low) / step) + 1 }, (_, i) => ({ value: low + i * step, y: y(low + i * step) })),
    };
  }

  /** 2-Look OLL and PLL: [set, look, name, algorithm]. Checked on the cube above by CfopTrainer.test.tsx. */
  const ALGORITHMS = [
    ["OLL", 1, "dot", "F R U R' U' F' f R U R' U' f'"], ["OLL", 1, "lShape", "f R U R' U' f'"], ["OLL", 1, "line", "F R U R' U' F'"],
    ["OLL", 2, "Sune", "R U R' U R U2 R'"], ["OLL", 2, "Antisune", "R U2 R' U' R U' R'"],
    ["OLL", 2, "H", "R U R' U R U' R' U R U2 R'"], ["OLL", 2, "Pi", "R U2 R2 U' R2 U' R2 U2 R"],
    ["OLL", 2, "U", "R2 D R' U2 R D' R' U2 R'"], ["OLL", 2, "T", "r U R' U' r' F R F'"], ["OLL", 2, "L", "F R' F' r U R U' r'"],
    ["PLL", 1, "T-Perm", "R U R' U' R' F R2 U' R' U' R U R' F'"], ["PLL", 1, "Y-Perm", "F R U' R' U' R U R' F' R U R' U' R' F R F'"],
    ["PLL", 2, "Ua-Perm", "M2 U M U2 M' U M2"], ["PLL", 2, "Ub-Perm", "M2 U' M U2 M' U' M2"],
    ["PLL", 2, "H-Perm", "M2 U M2 U2 M2 U M2"], ["PLL", 2, "Z-Perm", "M' U M2 U M2 U M' U2 M2 U'"],
  ].map(([set, look, name, moves]) => ({ set, look, name, moves }));
  /** The cube that these moves solve. */
  const solvedBy = (moves) =>
    net(moves.split(" ").reverse().map((move) => (move.endsWith("2") ? move : move.endsWith("'") ? move[0] : `${move}'`)).join(" "));

  const HOLD_MS = 550, GONE_MS = 160, STOP_MS = 220, MIN_SOLVE_MS = 1000;
  /**
   * Virtual Stackmat. It gets "is a still hand in the zone" for each picture and says when to arm, start and stop.
   * Single lost pictures are ignored; the start and stop are counted from the moment the hand really moved.
   */
  function stackmat() {
    let state = "idle", since = null, startedAt = 0;
    return {
      get state() { return state; },
      reset() { state = "wait"; since = null; },
      update(present, now) {
        const lasts = (wanted, ms) => {
          if (!wanted) { since = null; return false; }
          since ??= now;
          return now - since >= ms;
        };
        if (state === "idle" && lasts(present, HOLD_MS)) {
          state = "ready"; since = null;
          return { type: "arm" };
        }
        if (state === "ready" && lasts(!present, GONE_MS)) {
          startedAt = since; state = "running"; since = null;
          return { type: "start", at: startedAt };
        }
        if (state === "running" && now - startedAt >= MIN_SOLVE_MS && lasts(present, STOP_MS)) {
          const at = since;
          state = "wait"; since = null;
          return { type: "stop", at };
        }
        // The hands must leave the zone before the next attempt.
        if (state === "wait" && lasts(!present, GONE_MS * 2)) { state = "idle"; since = null; }
        return null;
      },
    };
  }

  const inside = ([x, y], zone) => x >= zone.x && x <= zone.x + zone.w && y >= zone.y && y <= zone.y + zone.h;
  /** Hands from MediaPipe: is one of them in the zone and almost still? `sensitivity` is 1-10. */
  function handInZone(hands, before, zone, seconds, sensitivity) {
    const limit = 0.1 + sensitivity * 0.09; // widths of the picture per second
    return hands.some((hand) => {
      if (!inside(hand, zone)) return false;
      const nearest = Math.min(...before.map((old) => Math.hypot(hand[0] - old[0], hand[1] - old[1])));
      return before.length > 0 && nearest / Math.max(seconds, 0.01) <= limit;
    });
  }
  /** Grey pictures (one byte per pixel): does enough of the zone differ from the empty desk? */
  function zoneChanged(grey, empty, width, height, zone, sensitivity) {
    const x0 = Math.floor(zone.x * width), x1 = Math.ceil((zone.x + zone.w) * width);
    const y0 = Math.floor(zone.y * height), y1 = Math.ceil((zone.y + zone.h) * height);
    const isIn = (i) => i % width >= x0 && i % width < x1 && Math.floor(i / width) >= y0 && Math.floor(i / width) < y1;
    let light = 0, outside = 0, changed = 0, total = 0;
    for (let i = 0; i < grey.length; i += 1) if (!isIn(i)) { light += grey[i] - empty[i]; outside += 1; }
    light = outside ? light / outside : 0; // the camera changed its exposure
    for (let i = 0; i < grey.length; i += 1) if (isIn(i)) { total += 1; if (Math.abs(grey[i] - empty[i] - light) > 24) changed += 1; }
    return total > 0 && changed / total >= 0.2 - sensitivity * 0.016; // 12% of the zone at 5: one hand
  }

  return { scramble, net, clock, chart, ALGORITHMS, solvedBy, stackmat, handInZone, zoneChanged };
})();
