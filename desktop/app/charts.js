(() => {
  "use strict";
  const types = [
    "Scatter",
    "Histogram",
    "Box",
    "Violin",
    "Heatmap",
    "Geographic",
    "PCA",
    "Network",
  ];
  const palettes = {
    Grove: [
      "#147562",
      "#cb572d",
      "#5364a0",
      "#ac7922",
      "#9b4870",
      "#51852e",
      "#307993",
      "#594334",
    ],
    Ocean: [
      "#195589",
      "#d57900",
      "#008263",
      "#bd598b",
      "#3898cd",
      "#a2411b",
      "#605b94",
      "#494a38",
    ],
    Berry: [
      "#8c345a",
      "#476a98",
      "#a9801d",
      "#34766b",
      "#7455ab",
      "#bc5439",
      "#438235",
      "#57535a",
    ],
  };
  const unique = (a) => [...new Set(a)],
    sum = (a) => a.reduce((s, n) => s + n, 0),
    range = (n) => Array.from({ length: n }, (_, i) => i);
  const check = (ok, msg) => {
    if (!ok) throw Error(msg);
  };
  const clean = (v) =>
    typeof v === "object"
      ? ""
      : String(v ?? "")
          .trim()
          .replace(/[\u0000-\u001f\ufffe\uffff]/g, " ");
  function number(v) {
    const s = clean(v);
    return s.length <= 50 &&
      /^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(s) &&
      Math.abs(+s) <= 1e50 &&
      (+s === 0 ? !/[1-9]/.test(s.split(/e/i)[0]) : Math.abs(+s) >= 1e-50)
      ? +s
      : NaN;
  }
  const label = (v) => {
    const s = clean(v);
    check(s.length <= 128, "Use category names of up to 128 characters.");
    return s;
  };
  function example() {
    return range(84).map((i) => {
      const k = i % 3;
      return {
        Habitat: ["Meadow", "Woodland", "Marsh"][k],
        Month: ["May", "June", "July", "August"][Math.floor(i / 3) % 4],
        Height: Math.round(25 + 14 * k + (i % 11) + 7 * Math.sin(i)),
        Width: Math.round(16 + 6 * k + (i % 11) + 6 * Math.cos(i * 4)),
        Cover: Math.round(44 + 10 * Math.cos(i) + (i % 30)),
        Longitude: (-124 + 1.6 * k + Math.sin(i)).toFixed(3),
        Latitude: (40 - 2 * k + 1.5 * Math.cos(i * 4)).toFixed(3),
      };
    });
  }
  function defaults(rows, type) {
    check(
      rows.length && rows.length <= 10000,
      "Choose a table with 1–10,000 rows.",
    );
    const cols = new Set();
    for (const r of rows) {
      for (const key of Object.keys(r)) {
        if (key) cols.add(key);
        check(
          key.length <= 128 && cols.size <= 128,
          "Use at most 128 fields with names up to 128 characters.",
        );
      }
    }
    const keys = [...cols];
    const nums = keys.filter((k) =>
      rows.slice(0, 100).some((r) => Number.isFinite(number(r[k]))),
    );
    const cats = keys.filter((k) => !nums.includes(k));
    const group =
      cats.find((k) => unique(rows.map((r) => r[k])).length <= 8) || "";
    let x = nums[0] || keys[0],
      y = nums[1] || nums[0] || keys[1];
    if (type === "Geographic") {
      x =
        keys.find((k) => /^(decimal)?(longitude|lon|long|lng)$/i.test(k)) || x;
      y = keys.find((k) => /^(decimal)?(latitude|lat)$/i.test(k)) || y;
    }
    if (["Network", "Heatmap"].includes(type)) {
      const labels = unique([...cats, ...keys]);
      x = labels[0];
      y = labels[1] || x;
    }
    return {
      type,
      keys,
      x,
      y,
      group,
      value: nums[0] || x,
      features: nums.slice(0, 12),
      bins: 12,
    };
  }
  // Orthogonal Jacobi rotations diagonalize the sample correlation matrix.
  function pca(points, features) {
    const n = points.length,
      d = features.length,
      idx = range(d);
    check(n >= 3, "PCA needs at least three complete rows.");
    const columns = idx.map((j) => {
      const a = points.map((p) => p.values[j]);
      const mean = sum(a) / n,
        sd = Math.sqrt(sum(a.map((v) => (v - mean) ** 2)) / (n - 1));
      check(
        sd > 0 && a.some((v) => v !== a[0]),
        `Remove constant field: ${features[j]}`,
      );
      return a.map((v) => (v - mean) / sd);
    });
    const A = columns.map((a) =>
        columns.map((b) => sum(a.map((v, i) => v * b[i])) / (n - 1)),
      ),
      V = idx.map((i) => idx.map((j) => +(i === j)));
    for (let round = 0; round < 60; round++) {
      let done = true;
      for (const i of idx)
        for (let j = i + 1; j < d; j++) {
          if (Math.abs(A[i][j]) < 1e-12) continue;
          done = false;
          const theta = Math.atan2(2 * A[i][j], A[j][j] - A[i][i]) / 2,
            c = Math.cos(theta),
            s = Math.sin(theta);
          function rotate(r) {
            const x = r[i],
              y = r[j];
            r[i] = c * x - s * y;
            r[j] = s * x + c * y;
          }
          A.forEach(rotate);
          V.forEach(rotate);
          for (const k of idx) {
            const x = A[i][k],
              y = A[j][k];
            A[i][k] = c * x - s * y;
            A[j][k] = s * x + c * y;
          }
        }
      if (done) break;
    }
    const top = [...idx].sort((i, j) => A[j][j] - A[i][i]).slice(0, 2),
      variance = top.map((j) => Math.max(0, A[j][j] / d));
    return {
      variance,
      data: points.map(({ row, group }, i) => {
        const [x, y] = top.map((j) =>
          A[j][j] < 1e-12 ? 0 : sum(idx.map((k) => columns[k][i] * V[k][j])),
        );
        return { row, x, y, group };
      }),
    };
  }
  function prepare(rows, settings) {
    const { type, x, y, group, features, bins, value } = {
      ...defaults(rows, settings.type),
      ...settings,
    };
    const data = [],
      groups = new Map(),
      cells = new Map(),
      nodes = new Set();
    let used = 0;
    if (type === "PCA")
      check(
        features.length >= 2 && features.length <= 12,
        "Select 2–12 numeric fields.",
      );
    rows.forEach((r, i) => {
      const row = i + 1,
        get = (k) => (Object.hasOwn(r, k) ? r[k] : undefined);
      const cat = () => (group ? label(get(group)) || "(missing)" : "All");
      if (type === "Network" || type === "Heatmap") {
        const a = label(get(x)),
          b = label(get(y));
        if (!a || !b) return;
        if (type === "Network") {
          nodes.add(a).add(b);
          check(
            nodes.size <= 60 && data.length < 1500,
            "Network limit: 60 nodes and 1,500 edges.",
          );
          data.push({ source: a, target: b });
        } else {
          const v = number(get(value));
          if (!Number.isFinite(v)) return;
          const key = JSON.stringify([a, b]);
          if (!cells.has(key))
            cells.set(key, { x: a, y: b, mean: 0, count: 0 });
          const cell = cells.get(key);
          cell.mean += v;
          cell.count++;
        }
      } else if (type === "PCA") {
        const values = features.map((k) => number(get(k)));
        if (!values.every(Number.isFinite)) return;
        data.push({ row, values, group: cat() });
      } else if (["Box", "Violin"].includes(type)) {
        const v = number(get(y));
        if (!Number.isFinite(v)) return;
        const key = cat();
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(v);
      } else {
        const a = number(get(x)),
          b = number(get(y));
        if (!Number.isFinite(a)) return;
        if (type === "Histogram") data.push(a);
        else {
          if (
            !Number.isFinite(b) ||
            (type === "Geographic" && (Math.abs(a) > 180 || Math.abs(b) > 90))
          )
            return;
          data.push({ row, x: a, y: b, group: cat() });
        }
      }
      used++;
    });
    check(used, "No valid observations. Check the selected fields.");
    if (type === "Histogram") {
      check(
        Number.isInteger(bins) && bins >= 1 && bins <= 60,
        "Choose 1–60 bins.",
      );
      const min = Math.min(...data),
        max = Math.max(...data),
        n = max === min ? 1 : bins;
      const output = range(n).map((i) => ({
        from: min + ((max - min) * i) / n,
        to: i === n - 1 ? max : min + ((max - min) * (i + 1)) / n,
        count: 0,
      }));
      for (const v of data)
        output[
          n === 1
            ? 0
            : Math.min(n - 1, Math.floor(((v - min) / (max - min)) * n))
        ].count++;
      return { used, data: output };
    }
    if (type === "Heatmap") {
      const output = [...cells.values()];
      for (const c of output) c.mean /= c.count;
      check(
        ["x", "y"].every((k) => unique(output.map((p) => p[k])).length <= 24),
        "Heatmap limit: 24 categories per axis.",
      );
      return { used, data: output };
    }
    if (groups.size) {
      check(groups.size <= 8, "Choose a field with at most eight groups.");
      for (const [group, a] of groups) {
        a.sort((a, b) => a - b);
        function q(p) {
          const t = p * (a.length - 1),
            i = Math.floor(t);
          return a[i] + (a[Math.ceil(t)] - a[i]) * (t - i);
        }
        data.push({
          group,
          count: a.length,
          min: a[0],
          q1: q(0.25),
          median: q(0.5),
          q3: q(0.75),
          max: a.at(-1),
        });
      }
      return { used, data, groups };
    }
    check(
      unique(data.map((p) => p.group)).length <= 8,
      "Choose a field with at most eight groups.",
    );
    if (type === "PCA") return { used, ...pca(data, features) };
    return { used, data, nodes: [...nodes] };
  }
  function ticks(lo, hi, whole = false, count = 5) {
    const target = (hi - lo) / count,
      unit = 10 ** Math.floor(Math.log10(target));
    const step = Math.max(
      whole ? 1 : 0,
      unit *
        [1, 2, 5, 10].reduce((a, b) =>
          Math.abs(target / unit - a) < Math.abs(target / unit - b) ? a : b,
        ),
    );
    const first = Math.ceil(lo / step),
      last = Math.floor(hi / step);
    if (!Number.isSafeInteger(first) || !Number.isSafeInteger(last))
      return [lo, hi];
    return unique(
      range(Math.min(15, last - first + 1)).map((i) =>
        Number(((first + i) * step).toPrecision(14)),
      ),
    );
  }
  if (typeof module !== "undefined")
    module.exports = { prepare, example, types, ticks };
  if (typeof window === "undefined") return;

  const fmt = (n) => (typeof n === "number" ? String(+n.toPrecision(5)) : n);
  const short = (v, n = 16) => (v.length > n ? v.slice(0, n - 1) + "…" : v);
  const ns = "http://www.w3.org/2000/svg";
  function svgNode(parent, name, attrs = {}, text) {
    const e = document.createElementNS(ns, name);
    for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
    if (text != null) e.textContent = text;
    parent?.append(e);
    return e;
  }
  function domain(a) {
    let lo = Math.min(...a),
      hi = Math.max(...a);
    const pad = (hi - lo) * 0.065 || Math.abs(lo) * 0.1 || 1;
    return [lo - pad, hi + pad];
  }
  function figure(model, c, notes, demo) {
    const { data, used, variance, nodes, groups } = model,
      { type } = c;
    const colors = palettes[c.palette],
      ink = "#203833",
      muted = "#536762";
    const title =
      c.title ||
      {
        Scatter: `${c.y} by ${c.x}`,
        Histogram: `Distribution of ${c.x}`,
        Box: c.y,
        Violin: c.y,
        Heatmap: `Mean ${c.value}`,
        Network: `${c.x} and ${c.y}`,
        Geographic: "Observation locations",
        PCA: "Principal components",
      }[type] ||
      type;
    const svg = svgNode(null, "svg", {
      width: 900,
      height: 580,
      viewBox: "0 0 900 580",
      role: "img",
      "aria-label": `${title}, ${used} observations`,
      "font-family": "Arial, sans-serif",
      fill: ink,
    });
    const add = (name, attrs) => svgNode(svg, name, attrs),
      rect = (x, y, width, height, fill, a) =>
        add("rect", { x, y, width, height, fill, ...a }),
      line = (x1, y1, x2, y2, stroke = "#dbe4df", width = 1) =>
        add("line", { x1, y1, x2, y2, stroke, "stroke-width": width }),
      dot = (cx, cy, r, fill, a) => add("circle", { cx, cy, r, fill, ...a });
    const text = (x, y, v, size = 15, anchor = "middle", a) =>
      svgNode(
        svg,
        "text",
        { x, y, "font-size": size, "text-anchor": anchor, ...a },
        v,
      );
    function tip(e, obj) {
      const msg =
        typeof obj === "string"
          ? obj
          : Object.entries(obj)
              .map(([k, v]) => `${k}: ${fmt(v)}`)
              .join(" · ");
      svgNode(e, "title", {}, msg);
      return e;
    }
    rect(0, 0, 900, 580, "#fff");
    rect(32, 29, 5, 32, colors[0]);
    text(50, 54, short(title, 36), 29, "start", {
      "font-family": "Georgia, serif",
    });
    text(
      865,
      48,
      `${demo ? "DEMO   /   " : ""}${type.toUpperCase()}   ·   n = ${used}`,
      14,
      "end",
      { fill: muted, "font-weight": 600 },
    );
    const L = 112,
      R = 850,
      T = 120,
      B = 478,
      W = R - L,
      H = B - T;
    function axis(horizontal, values, name, steps = 5) {
      const [lo, hi] = values;
      const scale = (v) =>
        horizontal
          ? L + (W * (v - lo)) / (hi - lo)
          : B - (H * (v - lo)) / (hi - lo);
      const marks =
        type === "Geographic" && c.world
          ? range(steps + 1).map((i) => lo + ((hi - lo) * i) / steps)
          : ticks(lo, hi, type === "Histogram", steps);
      for (const v of marks) {
        const p = scale(v);
        if (c.grid) {
          if (horizontal) line(p, T, p, B);
          else line(L, p, R, p);
        }
        const tick =
          new Set(marks.map(fmt)).size === marks.length ? fmt(v) : String(v);
        if (horizontal) text(p, B + 24, tick, 14, "middle", { fill: muted });
        else text(L - 10, p + 5, tick, 13, "end", { fill: muted });
      }
      axisLabel(horizontal, name);
      return scale;
    }
    function axisLabel(horizontal, name) {
      if (horizontal) text((L + R) / 2, 557, short(name, 70), 17);
      else
        text(23, (T + B) / 2, short(name, 36), 17, "middle", {
          transform: `rotate(-90 23 ${(T + B) / 2})`,
        });
    }
    function categories(horizontal, vals, name) {
      const size = (horizontal ? W : H) / vals.length;
      const at = (i) => (horizontal ? L : T) + (i + 0.5) * size;
      vals.forEach((v, i) => {
        const x = at(i);
        tip(
          horizontal
            ? text(x, B + 22, short(v, Math.min(16, Math.floor(size / 8))), 14)
            : text(L - 8, x + 4, short(v, 10), 13, "end"),
          v,
        );
      });
      axisLabel(horizontal, name);
      return [size, at];
    }
    const legend = (msg) => text(50, 90, msg, 15, "start", { fill: muted });
    if (type === "Histogram") {
      const Y = axis(
          false,
          [0, Math.max(...data.map((p) => p.count))],
          c.ylabel || "Count",
        ),
        w = W / data.length;
      axisLabel(true, c.xlabel || c.x);
      legend(
        `${data.length} ${data.length === 1 ? "bin" : "equal-width bins"}   /   ${fmt(data[0].from)} – ${fmt(data.at(-1).to)}`,
      );
      data.forEach((p, i) => {
        const x = L + w * i,
          y = Y(p.count);
        tip(rect(x + 1, y, w - 2, B - y, colors[0], { rx: 2 }), p);
        if (
          i % Math.ceil(data.length / 6) === 0 &&
          i < data.length - Math.ceil(data.length / 12) + 1
        )
          text(x, B + 24, fmt(p.from), 13);
      });
      if (data.length > 1) text(R, B + 24, fmt(data.at(-1).to), 13);
    } else if (groups) {
      const Y = axis(
        false,
        domain(data.flatMap((p) => [p.min, p.max])),
        c.ylabel || c.y,
      );
      const [w, X] = categories(
        true,
        data.map((p) => p.group),
        c.xlabel || c.group || "Group",
      );
      legend(
        type === "Box"
          ? "Box: middle 50%   /   Line: median   /   Whiskers: min–max"
          : "Gaussian density   /   Bar: middle 50%   /   Dot: median",
      );
      data.forEach((p, i) => {
        const x = X(i),
          r = Math.min(64, w * 0.36),
          color = colors[i];
        const a = groups.get(p.group);
        line(x, Y(p.min), x, Y(p.max), color, 2);
        if (type === "Box") {
          for (const v of [p.min, p.max])
            line(x - r / 2, Y(v), x + r / 2, Y(v), color, 2);
          tip(
            rect(x - r, Y(p.q3), 2 * r, Math.max(1, Y(p.q1) - Y(p.q3)), color, {
              "fill-opacity": 0.25,
              stroke: color,
              "stroke-width": 2,
            }),
            p,
          );
          tip(line(x - r, Y(p.median), x + r, Y(p.median), color, 4), p);
        } else {
          if (p.max > p.min) {
            const mean = sum(a) / a.length,
              sd = Math.sqrt(
                sum(a.map((v) => (v - mean) ** 2)) / (a.length - 1),
              );
            const h = 1.06 * sd * a.length ** -0.2;
            const values = range(81).map(
              (j) => p.min + (j * (p.max - p.min)) / 80,
            );
            const density = values.map((t) =>
              sum(a.map((v) => Math.exp(-0.5 * ((v - t) / h) ** 2))),
            );
            const peak = Math.max(...density);
            const side = (sign) =>
              values.map(
                (v, j) => `${x + (sign * r * density[j]) / peak},${Y(v)}`,
              );
            tip(
              add("polygon", {
                points: side(1).concat(side(-1).reverse()).join(" "),
                fill: color,
                "fill-opacity": 0.48,
                stroke: color,
              }),
              p,
            );
          }
          line(x, Y(p.q1), x, Y(p.q3), ink, 5);
          tip(
            dot(x, Y(p.median), 5, "white", { stroke: ink, "stroke-width": 2 }),
            p,
          );
        }
      });
    } else if (type === "Heatmap") {
      const xs = unique(data.map((p) => p.x)),
        ys = unique(data.map((p) => p.y)),
        [w, X] = categories(true, xs, c.xlabel || c.x),
        [h, Y] = categories(false, ys, c.ylabel || c.y);
      const vals = data.map((p) => p.mean),
        lo = Math.min(...vals),
        hi = Math.max(...vals);
      legend(`Mean of ${short(c.value, 30)}`);
      text(550, 90, fmt(lo), 14, "end");
      range(16).forEach((i) =>
        rect(560 + 12 * i, 77, 12, 14, colors[0], {
          "fill-opacity": 0.11 + (0.89 * i) / 15,
        }),
      );
      text(762, 90, fmt(hi), 14, "start");
      for (const p of data) {
        const x = X(xs.indexOf(p.x)),
          y = Y(ys.indexOf(p.y)),
          t = hi === lo ? 1 : (p.mean - lo) / (hi - lo);
        tip(
          rect(x - w / 2 + 1, y - h / 2 + 1, w - 2, h - 2, colors[0], {
            rx: 3,
            "fill-opacity": 0.11 + 0.89 * t,
          }),
          p,
        );
        if (w > 80 && h > 23)
          tip(
            text(x, y + 5, fmt(p.mean), 14, "middle", {
              fill: t > 0.65 ? "white" : ink,
            }),
            p,
          );
      }
    } else if (type === "Network") {
      legend(
        `${nodes.length} nodes   /   ${short(c.x)} ↔ ${short(c.y)}   /   Undirected edges`,
      );
      const coords = new Map(
        nodes.map((v, i) => {
          const a = (i * 2 * Math.PI) / nodes.length;
          return [v, [450 + 285 * Math.cos(a), 313 + 184 * Math.sin(a)]];
        }),
      );
      const degree = new Map(nodes.map((v) => [v, 0]));
      for (const p of data) {
        const [x, y] = coords.get(p.source);
        for (const key of [p.source, p.target])
          degree.set(key, degree.get(key) + 1);
        const e =
          p.source === p.target
            ? dot(x + 10, y - 10, 13, "none", { stroke: colors[0] })
            : line(x, y, ...coords.get(p.target), colors[0], 1.6);
        e.setAttribute("opacity", 0.4);
        tip(e, p);
      }
      for (const [v, [x, y]] of coords) {
        const n = degree.get(v);
        tip(
          dot(x, y, Math.min(17, c.radius + Math.sqrt(n) * 2), colors[0], {
            stroke: "white",
            "stroke-width": 2,
          }),
          `${v} · degree ${n}`,
        );
        if (nodes.length <= 24)
          tip(
            text(
              x + (x < 450 ? -20 : 20),
              y + 5,
              short(v, 14),
              14,
              x < 450 ? "end" : "start",
            ),
            v,
          );
      }
    } else {
      const names = unique(data.map((p) => p.group));
      names.forEach((name, i) => {
        const x = 53 + (i % 4) * 205,
          y = 79 + 21 * Math.floor(i / 4);
        dot(x, y, 5, colors[i]);
        tip(text(x + 12, y + 5, short(name, 20), 14, "start"), name);
      });
      const geo = type === "Geographic";
      const dx = domain(data.map((p) => p.x)),
        dy = domain(data.map((p) => p.y));
      // Equal display units keep PCA score distances meaningful.
      const units = Math.max((dx[1] - dx[0]) / W, (dy[1] - dy[0]) / H);
      const scale = (k, j) => {
        const horizontal = j === 0,
          limit = horizontal ? 180 : 90;
        let bounds = horizontal ? dx : dy;
        if (variance) {
          const center = sum(bounds) / 2,
            half = (units * (horizontal ? W : H)) / 2;
          bounds = [center - half, center + half];
        }
        if (geo)
          bounds = c.world
            ? [-limit, limit]
            : [Math.max(-limit, bounds[0]), Math.min(limit, bounds[1])];
        const name = variance
          ? `PC${j + 1} (${(100 * variance[j]).toFixed(1)}%)`
          : geo
            ? horizontal
              ? "Longitude (°)"
              : "Latitude (°)"
            : c[k];
        return axis(
          horizontal,
          bounds,
          c[k + "label"] || name,
          geo && c.world ? 6 : 5,
        );
      };
      const X = scale("x", 0),
        Y = scale("y", 1);
      for (const p of data)
        tip(
          dot(X(p.x), Y(p.y), c.radius, colors[names.indexOf(p.group)], {
            stroke: "#fff",
            "stroke-width": 1,
            "fill-opacity": 0.8,
          }),
          p,
        );
    }
    for (const [noteIndex, { x, y, body }] of notes.entries()) {
      const width = Math.min(440, body.length * 9 + 24),
        left = Math.max(6, Math.min(894 - width, x + 10)),
        top = y < 52 ? y + 12 : y - 43;
      line(x, y, left + 8, top + 15, ink, 1.5);
      dot(x, y, 3, ink);
      rect(left, top, width, 29, ink, { rx: 6, "data-note": noteIndex });
      text(left + width / 2, top + 20, body, 14, "middle", {
        fill: "#fff",
        "font-family": "monospace",
        "data-note": noteIndex,
      });
    }
    return svg;
  }

  function el(parent, tag, body, cls) {
    const node = document.createElement(tag);
    if (body != null) node.textContent = body;
    if (cls) node.className = cls;
    parent.append(node);
    return node;
  }
  function button(parent, name, run, cls) {
    const b = el(parent, "button", name, cls);
    b.type = "button";
    b.addEventListener("click", run);
    return b;
  }
  function select(parent, title, items, current, change) {
    const label = el(parent, "label", title),
      s = el(label, "select");
    for (const [key, value] of items) {
      const o = el(s, "option", value);
      o.value = key;
      o.selected = key === current;
    }
    s.addEventListener("change", () => change(s.value));
    return s;
  }
  function input(parent, title, value, oninput) {
    const label = el(parent, "label", title),
      t = el(label, "input");
    t.value = value;
    t.maxLength = 48;
    t.addEventListener("input", () => oninput(t.value));
    return t;
  }
  async function png(xml) {
    const url = URL.createObjectURL(new Blob([xml], { type: "image/svg+xml" }));
    try {
      const img = new Image();
      img.src = url;
      await img.decode();
      const canvas = document.createElement("canvas");
      canvas.width = 1800;
      canvas.height = 1160;
      canvas.getContext("2d").drawImage(img, 0, 0, 1800, 1160);
      const blob = await new Promise((r) => canvas.toBlob(r, "image/png"));
      return new Uint8Array(await blob.arrayBuffer());
    } finally {
      URL.revokeObjectURL(url);
    }
  }
  function safeCSV(data) {
    return data.map((row) =>
      Object.fromEntries(
        Object.entries(row).map(([k, v]) => [
          k,
          typeof v === "string" && /^\s*[=+@-]/.test(v) ? `'${v}` : v,
        ]),
      ),
    );
  }
  window.dyohelixPages = window.dyohelixPages || {};
  window.dyohelixPages.charts = async (root, kit) => {
    const app = el(root, "div", null, "chart-studio"),
      source = el(app, "div", null, "chart-source"),
      menu = el(app, "div", null, "chart-types"),
      body = el(app, "div", null, "chart-body"),
      settings = el(body, "div", null, "chart-settings"),
      preview = el(body, "div", null, "chart-preview"),
      paper = el(preview, "div", null, "chart-paper"),
      status = el(preview, "div", null, "chart-status"),
      tools = el(preview, "div", null, "chart-tools"),
      actions = el(preview, "div", null, "chart-actions");
    status.setAttribute("role", "status");
    let rows = [],
      model,
      c,
      svg,
      version = 0,
      notes = [],
      type = "Scatter",
      demo = true;
    const files = kit.project.files.filter((f) =>
      /\.(csv|tsv|xlsx|json)$/i.test(f.name),
    );
    const first = files.find((f) => f.id === kit.file?.id) || files[0];
    const file = select(
      source,
      "Data source",
      [
        ...files.map((f) => [f.id, f.name]),
        ["", "Demo · Meadow survey (synthetic)"],
      ],
      first?.id || "",
      load,
    );
    button(source, "Import table", async () => {
      try {
        const chosen = await kit.choose();
        if (!app.isConnected || !chosen?.length) return;
        const item = chosen.find((f) => /\.(csv|tsv|xlsx|json)$/i.test(f.name));
        if (item) kit.go("charts", item.id);
        else kit.notice("Choose a CSV, TSV, JSON array or XLSX table.");
      } catch (e) {
        kit.notice(e.message);
      }
    });
    el(source, "small", "Local only");
    const tabs = types.map((t) =>
      button(menu, t, () => {
        if (t !== type && rows.length) configure(t);
      }),
    );
    const annotation = input(tools, "Note", "", () => {});
    annotation.placeholder = "Type a note, then click the figure";
    const undo = button(tools, "Undo note", () => {
      notes.pop();
      draw();
    });
    const format = select(
      actions,
      "Format",
      [
        ["svg", "SVG · vector"],
        ["png", "PNG · 2×"],
        ["csv", "CSV · plotted data"],
      ],
      "svg",
      () => {},
    );
    const save = button(
        actions,
        "Save to project",
        () => output(true),
        "primary",
      ),
      exportBtn = button(actions, "Export…", () => output(false)),
      print = button(actions, "Print / PDF", () => window.print());
    async function output(project) {
      if (!svg) return;
      const ext = format.value,
        name = `${demo ? "demo-" : ""}${type.toLowerCase()}.${ext}`;
      const details = {
        chart: type,
        observations: model.used,
        synthetic: demo,
      };
      const xml = new XMLSerializer().serializeToString(svg);
      try {
        const bytes =
          ext === "svg"
            ? xml
            : ext === "png"
              ? await png(xml)
              : kit.csv(safeCSV(model.data));
        if (!app.isConnected) return;
        if (project) {
          await kit.save(name, bytes, details);
          kit.notice(`Saved ${name} to project.`);
        } else await kit.export(name, bytes);
      } catch (e) {
        kit.notice(e.message);
      }
    }
    function controls(enabled) {
      for (const b of [save, exportBtn, print, annotation])
        b.disabled = !enabled;
      undo.disabled = !enabled || !notes.length;
    }
    function fail(message) {
      controls(false);
      paper.replaceChildren();
      svg = null;
      el(paper, "p", message, "chart-error");
      status.textContent = "";
    }
    function draw() {
      try {
        svg = figure(model, c, notes, demo);
        paper.replaceChildren(svg);
        controls(true);
        status.textContent = `${demo ? "Synthetic example  ·  " : ""}${model.used.toLocaleString()} rows used  ·  ${(rows.length - model.used).toLocaleString()} skipped  ·  ${notes.length ? "Click a note to edit or move it" : "Hover for values"}`;
        svg.addEventListener("click", (e) => {
          const body = clean(annotation.value);
          if (!body && e.target.hasAttribute("data-note")) {
            const [note] = notes.splice(
              Number(e.target.getAttribute("data-note")),
              1,
            );
            annotation.value = note.body;
            draw();
            annotation.focus();
            return;
          }
          if (!body) {
            annotation.focus();
            return;
          }
          if (notes.length >= 20) {
            kit.notice("Limit: 20 notes. Undo a note first.");
            return;
          }
          const { x, y } = new DOMPoint(e.clientX, e.clientY).matrixTransform(
            svg.getScreenCTM().inverse(),
          );
          notes.push({ x, y, body });
          annotation.value = "";
          draw();
        });
      } catch (e) {
        fail(e.message);
      }
    }
    function refresh() {
      notes = [];
      model = null;
      try {
        model = prepare(rows, c);
        draw();
      } catch (e) {
        fail(e.message);
      }
    }
    function configure(t) {
      type = t;
      c = {
        ...defaults(rows, t),
        palette: c?.palette || "Grove",
        grid: c?.grid ?? true,
        radius: c?.radius || 6,
        title: "",
        xlabel: "",
        ylabel: "",
        world: false,
      };
      tabs.forEach((b) =>
        b.setAttribute("aria-pressed", String(b.textContent === t)),
      );
      settings.replaceChildren();
      el(settings, "small", "Mapping");
      const fields = c.keys.map((k) => [k, k]);
      const map = (key, title, items = fields) =>
        select(settings, title, items, c[key], (v) => {
          c[key] = v;
          refresh();
        });
      const options = (a) => a.map((k) => [k, k]);
      const style = (key, title, items) =>
        select(settings, title, options(items), String(c[key]), (v) => {
          c[key] = typeof c[key] === "number" ? +v : v;
          if (model) draw();
        });
      const geo = t === "Geographic",
        net = t === "Network",
        hist = t === "Histogram",
        box = ["Box", "Violin"].includes(t);
      if (t === "PCA") {
        el(settings, "div", "Standardized fields · 2–12", "hint");
        const list = el(settings, "div", null, "chart-list");
        for (const k of c.keys) {
          const l = el(list, "label"),
            check = el(l, "input");
          check.type = "checkbox";
          check.checked = c.features.includes(k);
          l.append(k);
          check.addEventListener("change", () => {
            c.features = check.checked
              ? [...c.features, k]
              : c.features.filter((a) => a !== k);
            refresh();
          });
        }
      } else {
        if (!box)
          map(
            "x",
            geo ? "Longitude" : net ? "Source" : hist ? "Measure" : "X field",
          );
        if (!hist)
          map(
            "y",
            geo ? "Latitude" : net ? "Target" : box ? "Measure" : "Y field",
          );
        if (t === "Heatmap") map("value", "Cell mean");
        if (hist)
          select(
            settings,
            "Bins",
            options(["5", "8", "12", "16", "20", "30", "40", "60"]),
            String(c.bins),
            (v) => {
              c.bins = +v;
              refresh();
            },
          );
        if (geo)
          select(
            settings,
            "Extent",
            [
              ["fit", "Fit points"],
              ["world", "World grid"],
            ],
            "fit",
            (v) => {
              c.world = v === "world";
              refresh();
            },
          );
      }
      if (!hist && !net && t !== "Heatmap")
        map("group", box ? "Group by" : "Color by", [["", "None"], ...fields]);
      el(settings, "small", "Appearance");
      style("palette", "Palette", Object.keys(palettes));
      if (net || geo || ["Scatter", "PCA"].includes(t))
        style("radius", "Point size", ["3", "4", "6", "8", "10"]);
      if (!net && t !== "Heatmap")
        select(
          settings,
          "Grid",
          [
            ["on", "Show"],
            ["off", "Hide"],
          ],
          c.grid ? "on" : "off",
          (v) => {
            c.grid = v === "on";
            if (model) draw();
          },
        );
      for (const [key, title] of [
        ["title", "Figure title"],
        ...(net
          ? []
          : [
              ["xlabel", "X label"],
              ["ylabel", "Y label"],
            ]),
      ]) {
        const field = input(settings, title, "", (v) => {
          c[key] = clean(v);
          if (model) draw();
        });
        field.placeholder = "Automatic";
      }
      refresh();
    }
    async function load(id) {
      const ticket = ++version;
      rows = [];
      settings.replaceChildren();
      tabs.forEach((b) => (b.disabled = true));
      fail("Reading table…");
      try {
        const next = id ? await kit.table(id) : example();
        if (ticket !== version || !app.isConnected) return;
        demo = !id;
        rows = next;
        configure(type);
        tabs.forEach((b) => (b.disabled = false));
      } catch (e) {
        if (ticket === version) fail(e.message);
      }
    }
    await load(file.value);
  };
})();
