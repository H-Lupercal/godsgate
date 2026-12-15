(() => {
  "use strict";
  const MiB = 1024 * 1024;
  class PreviewError extends Error {}
  function check(ok, msg = "Malformed or unsupported file.") {
    if (!ok) throw new PreviewError(msg);
  }
  const clip = (s, n = 500) => (s.length > n ? s.slice(0, n) + "…" : s);
  function filterRows(rows, cols, query, key, dir) {
    const q = query.trim().toLowerCase();
    const matches = q
      ? rows.filter((row) =>
          cols.some((c) =>
            String(row[c] ?? "")
              .toLowerCase()
              .includes(q),
          ),
        )
      : rows.slice();
    if (key != null) {
      const collator = new Intl.Collator(undefined, {
        numeric: true,
        sensitivity: "base",
      });
      const numeric = matches.every(
        (r) => !String(r[key] ?? "").trim() || Number.isFinite(Number(r[key])),
      );
      matches.sort((a, b) => {
        const x = String(a[key] ?? ""),
          y = String(b[key] ?? "");
        if (!x || !y) return Number(!x) - Number(!y);
        return dir * (numeric ? Number(x) - Number(y) : collator.compare(x, y));
      });
    }
    return matches;
  }
  function newick(s) {
    let i = 0,
      n = 0;
    function skip() {
      while (i < s.length) {
        if (/\s/.test(s[i])) i++;
        else if (s[i] === "[") {
          i = s.indexOf("]", i) + 1;
          check(i > 0);
        } else break;
      }
    }
    function parse(depth) {
      check(
        ++n <= 1000 && depth <= 80,
        "Tree exceeds 1,000 nodes or 80 levels.",
      );
      skip();
      const children = [];
      if (s[i] === "(") {
        do {
          i++;
          children.push(parse(depth + 1));
          skip();
        } while (s[i] === ",");
        check(s[i++] === ")");
        skip();
      }
      let name = "";
      if (s[i] === "'") {
        i++;
        while (true) {
          const end = s.indexOf("'", i);
          check(end >= 0);
          name += s.slice(i, end);
          i = end + 1;
          if (s[i] !== "'") break;
          name += "'";
          i++;
        }
      } else {
        const start = i;
        while (i < s.length && !/[(),:;\[\]]/.test(s[i])) i++;
        name = s.slice(start, i).trim();
      }
      check(name || children.length);
      skip();
      let length = "";
      if (s[i] === ":") {
        i++;
        skip();
        const start = i;
        while (i < s.length && /[\d.eE+-]/.test(s[i])) i++;
        length = s.slice(start, i);
        check(length && Number.isFinite(+length));
        skip();
      }
      return { name, children, length };
    }
    const root = parse(0);
    if (s[i] === ";") i++;
    skip();
    check(i === s.length, "Expected one Newick tree.");
    return root;
  }
  function references(s, ext) {
    const rows = [];
    function add(ref) {
      check(rows.length < 5000, "Limit: 5,000 references.");
      rows.push(ref);
    }
    if (ext === "ris") {
      let r = {},
        authors = [];
      function flush() {
        if (Object.keys(r).length || authors.length)
          add({
            Title: r.TI || r.T1 || r.CT || "",
            Authors: authors.join("; "),
            Year: r.PY || r.Y1 || r.DA || "",
            DOI: r.DO || "",
            Type: r.TY || "",
          });
        r = {};
        authors = [];
      }
      for (const line of s.split(/\r?\n/)) {
        const m = /^([A-Z0-9]{2})\s*-\s*(.*)$/.exec(line);
        if (!m) continue;
        const [, k, v] = m;
        if (k === "TY" || k === "ER") flush();
        if (k === "AU" || k === "A1") authors.push(v);
        else if (k !== "ER") r[k] = v;
      }
      flush();
    } else {
      const head = /@(\w+)\s*([{(])/g,
        field = /[\s,]*([\w-]+)\s*=\s*/y;
      let m;
      while ((m = head.exec(s))) {
        const end = m[2] === "(" ? ")" : "}";
        let i = head.lastIndex;
        function value(close) {
          let depth = 0,
            start = i;
          for (; i < s.length; i++) {
            if (s[i] === "\\") {
              i++;
              continue;
            }
            if (
              !depth &&
              (s[i] === close || (!close && (s[i] === "," || s[i] === end)))
            ) {
              const text = s.slice(start, i).trim();
              if (close) i++;
              return text;
            }
            if (s[i] === "{") depth++;
            if (s[i] === "}") depth--;
          }
          check(false, "Incomplete BibTeX entry.");
        }
        const key = value(null),
          r = Object.create(null);
        while (i < s.length) {
          field.lastIndex = i;
          const pair = field.exec(s);
          if (!pair) break;
          i = field.lastIndex;
          const opener = s[i];
          if (opener === "{" || opener === '"') i++;
          r[pair[1].toLowerCase()] = value(
            opener === "{" ? "}" : opener === '"' ? '"' : null,
          );
        }
        head.lastIndex = i;
        if (!/^(comment|string|preamble)$/i.test(m[1]))
          add({
            Title: r.title || "",
            Authors: r.author || "",
            Year: r.year || r.date || "",
            DOI: r.doi || "",
            Key: key,
            Type: m[1],
          });
      }
    }
    check(rows.length, "No recognized references.");
    return rows;
  }
  function paths(obj) {
    const out = [];
    let count = 0;
    function line(coords) {
      check(Array.isArray(coords) && coords.length);
      out.push(
        coords.map((p) => {
          check(++count <= 50000, "Limit: 50,000 coordinates.");
          check(
            Array.isArray(p) &&
              Number.isFinite(p[0]) &&
              Number.isFinite(p[1]) &&
              Math.abs(p[0]) <= 180 &&
              Math.abs(p[1]) <= 90,
            "Expected longitude and latitude in degrees.",
          );
          return p.slice(0, 2);
        }),
      );
    }
    function visit(g, depth) {
      check(depth <= 24);
      const c = g.coordinates;
      switch (g.type) {
        case "FeatureCollection":
        case "GeometryCollection":
          (g.features ?? g.geometries).forEach((x) => visit(x, depth + 1));
          break;
        case "Feature":
          if (g.geometry) visit(g.geometry, depth + 1);
          break;
        case "Point":
          line([c]);
          break;
        case "MultiPoint":
          c.forEach((p) => line([p]));
          break;
        case "LineString":
          line(c);
          break;
        case "MultiLineString":
        case "Polygon":
          c.forEach(line);
          break;
        case "MultiPolygon":
          c.forEach((poly) => poly.forEach(line));
          break;
        default:
          check(false, "Unsupported geometry.");
      }
    }
    visit(obj, 0);
    check(out.length, "No coordinates found.");
    return out;
  }
  function xmlGuard(s) {
    check(
      !/<!\s*(?:doctype|entity)|<\?(?!xml\s)/i.test(s),
      "XML declarations with entities, DTDs or processing instructions are not supported.",
    );
    check((s.match(/</g) || []).length <= 100000, "Too many XML tags.");
  }
  function jsonPreview(s) {
    // Format tokens rather than re-serializing parsed numbers or losing duplicate keys.
    JSON.parse(s);
    let out = "",
      depth = 0,
      quoted = false;
    for (let i = 0; i < s.length && out.length < 200000; i++) {
      const c = s[i];
      if (quoted) {
        out += c;
        if (c === "\\") out += s[++i];
        else if (c === '"') quoted = false;
      } else if (c === '"') {
        quoted = true;
        out += c;
      } else if (c === "{" || c === "[") {
        depth++;
        out += c + "\n" + "  ".repeat(Math.min(depth, 20));
      } else if (c === "}" || c === "]") {
        depth--;
        out += "\n" + "  ".repeat(Math.min(depth, 20)) + c;
      } else if (c === ",") out += ",\n" + "  ".repeat(Math.min(depth, 20));
      else if (c === ":") out += ": ";
      else if (!/\s/.test(c)) out += c;
    }
    return out.length >= 200000 ? out + "\n… preview truncated" : out;
  }
  function zipIndex(bytes) {
    // Inspect directory metadata only. Never inflate, follow paths or write entries.
    const d = new DataView(bytes.buffer, bytes.byteOffset, bytes.length),
      u = (i) => d.getUint16(i, true),
      v = (i) => d.getUint32(i, true);
    let e = bytes.length - 22;
    for (; e >= Math.max(0, bytes.length - 65557); e--)
      if (v(e) === 0x06054b50 && e + 22 + u(e + 20) === bytes.length) break;
    check(
      e >= Math.max(0, bytes.length - 65557) &&
        !v(e + 4) &&
        u(e + 8) === u(e + 10),
    );
    let pos = v(e + 16);
    const n = u(e + 10);
    check(
      n <= 5000 && pos + v(e + 12) === e,
      "Expected single-disk ZIP with at most 5,000 entries.",
    );
    const rows = [],
      decoder = new TextDecoder();
    for (let i = 0; i < n; i++) {
      check(pos + 46 <= e && v(pos) === 0x02014b50);
      const len = u(pos + 28);
      check(
        len <= 4096 && v(pos + 24) !== 0xffffffff && v(pos + 20) !== 0xffffffff,
      );
      const Name = decoder.decode(bytes.subarray(pos + 46, pos + 46 + len));
      rows.push({
        Name,
        Bytes: v(pos + 24),
        Packed: v(pos + 20),
        Encrypted: u(pos + 8) & 1 ? "Yes" : "No",
      });
      pos += 46 + len + u(pos + 30) + u(pos + 32);
    }
    check(pos === e);
    return rows;
  }
  function imageSize(w, h) {
    check(
      Number.isInteger(w) &&
        Number.isInteger(h) &&
        w > 0 &&
        h > 0 &&
        w <= 16384 &&
        h <= 16384 &&
        w * h <= 12000000,
      "Image must be ≤12 megapixels and ≤16,384 pixels per side.",
    );
  }
  function tiffTags(bytes) {
    // Read only the first directory and only the bounded numeric tags needed for display.
    const d = new DataView(bytes.buffer, bytes.byteOffset, bytes.length),
      le = d.getUint16(0) === 0x4949,
      u = (i) => d.getUint16(i, le),
      v = (i) => d.getUint32(i, le);
    check((le || u(0) === 0x4d4d) && u(2) === 42);
    const start = v(4),
      n = u(start),
      tags = {};
    check(n > 0 && n <= 512);
    for (let j = 0; j < n; j++) {
      const p = start + 2 + j * 12,
        id = u(p);
      if (
        ![
          256, 257, 258, 259, 262, 273, 274, 277, 278, 279, 284, 317, 338, 339,
        ].includes(id)
      )
        continue;
      const type = u(p + 2),
        count = v(p + 4);
      check(
        [3, 4].includes(type) &&
          count &&
          count <= ([273, 279].includes(id) ? 16384 : 4),
      );
      const size = type === 3 ? 2 : 4,
        base = size * count > 4 ? v(p + 8) : p + 8;
      tags["t" + id] = Array.from({ length: count }, (_, k) =>
        (size === 2 ? u : v)(base + k * size),
      );
    }
    const w = tags.t256?.[0],
      h = tags.t257?.[0];
    imageSize(w, h);
    const channels = tags.t277?.[0] ?? 1,
      bits = tags.t258?.[0],
      rows = Math.min(h, tags.t278?.[0] ?? h);
    check(
      ((channels === 1 &&
        [0, 1].includes(tags.t262?.[0]) &&
        [8, 16].includes(bits)) ||
        ([3, 4].includes(channels) && tags.t262?.[0] === 2 && bits === 8)) &&
        tags.t258.length === channels &&
        tags.t258.every((b) => b === bits) &&
        [1, 8, 32946].includes(tags.t259?.[0] ?? 1) &&
        [tags.t284, tags.t317, tags.t274, tags.t339].every(
          (a) => !a || a.every((x) => x === 1),
        ),
      "Expected upright, chunky, unpredicted raw or Deflate TIFF (8/16-bit gray or 8-bit RGB/RGBA).",
    );
    check(
      rows &&
        tags.t273?.length === Math.ceil(h / rows) &&
        tags.t279?.length === tags.t273.length,
    );
    let total = 0;
    tags.t273.forEach((offset, i) => {
      const length = tags.t279[i];
      total += length;
      check(length && offset + length <= bytes.length && total <= bytes.length);
    });
    return tags;
  }
  function marks(file, width, height, points) {
    return JSON.stringify(
      { sha256: file.sha256, width, height, points },
      null,
      2,
    );
  }
  if (typeof module !== "undefined")
    module.exports = {
      filterRows,
      newick,
      references,
      paths,
      xmlGuard,
      jsonPreview,
      zipIndex,
      imageSize,
      tiffTags,
      marks,
      rasterHeader,
    };
  if (typeof window === "undefined") return;

  function el(parent, tag, text, cls) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (cls) node.className = cls;
    parent.append(node);
    return node;
  }
  const hint = (p, s) => el(p, "p", s, "hint");
  const bar = (p) => el(p, "div", null, "controls");
  function button(p, label, fn, cls) {
    const b = el(p, "button", label, cls);
    b.type = "button";
    b.addEventListener("click", fn);
    return b;
  }
  function input(p, label) {
    const field = el(p, "input");
    field.placeholder = label;
    field.setAttribute("aria-label", label);
    field.maxLength = 100;
    return field;
  }
  function raster(p, w, h, description) {
    const c = el(p, "canvas");
    c.width = w;
    c.height = h;
    c.setAttribute("aria-label", description);
    return c;
  }
  function source(p, s) {
    const details = el(p, "details");
    el(details, "summary", "Source text");
    el(details, "pre", clip(s, 200000));
  }
  function grid(p, rows) {
    if (!rows.length) {
      hint(p, "No rows to display.");
      return;
    }
    const cols = Object.keys(rows[0]);
    check(cols.length, "No columns found.");
    const limit = Math.min(
      20000,
      Math.floor(500000 / Math.min(cols.length, 100)),
    );
    const data = rows.slice(0, limit),
      keys = cols.slice(0, 100);
    if (rows.length > limit || cols.length > 100)
      hint(
        p,
        `Search and sort cover the first ${data.length} rows and ${keys.length} columns of ${rows.length} × ${cols.length}.`,
      );
    const controls = bar(p),
      search = input(controls, "Filter all columns");
    search.type = "search";
    let page = 0,
      key = null,
      dir = 1,
      matches = data,
      timer;
    const prev = button(controls, "Previous", () => {
        page--;
        render();
      }),
      next = button(controls, "Next", () => {
        page++;
        render();
      }),
      status = el(controls, "span", null, "hint");
    status.setAttribute("aria-live", "polite");
    const viewport = el(p, "div", null, "v-scroll"),
      table = el(viewport, "table"),
      head = el(el(table, "thead"), "tr"),
      body = el(table, "tbody");
    const heads = keys.map((k) => {
      const cell = el(head, "th");
      const btn = button(cell, clip(k, 80), () => {
        dir = key === k ? -dir : 1;
        key = k;
        refresh();
      });
      btn.title = clip(k, 1000);
      return cell;
    });
    function render() {
      const start = page * 40;
      prev.disabled = !page;
      next.disabled = start + 40 >= matches.length;
      status.textContent = `${matches.length ? start + 1 : 0}–${Math.min(start + 40, matches.length)} of ${matches.length} rows · ${keys.length} columns`;
      heads.forEach((th, i) =>
        th.setAttribute(
          "aria-sort",
          keys[i] !== key ? "none" : dir === 1 ? "ascending" : "descending",
        ),
      );
      body.replaceChildren();
      viewport.scrollTop = 0;
      for (const row of matches.slice(start, start + 40)) {
        const tr = el(body, "tr");
        for (const k of keys) {
          const s = String(row[k] ?? "");
          el(tr, "td", clip(s)).title = clip(s, 2000);
        }
      }
    }
    function refresh() {
      matches = filterRows(data, keys, search.value, key, dir);
      page = 0;
      render();
    }
    search.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        if (p.isConnected) refresh();
      }, 150);
    });
    render();
  }
  function treeView(p, root) {
    let tips = 0,
      maxDepth = 1;
    function layout(node, d) {
      maxDepth = Math.max(maxDepth, d);
      node.d = d;
      node.children.forEach((child) => layout(child, d + 1));
      node.y = node.children.length
        ? (node.children[0].y + node.children.at(-1).y) / 2
        : 18 + tips++ * 22;
    }
    layout(root, 0);
    hint(
      p,
      `${tips} tips · Topology only, not scaled by branch length. Expand source for original lengths.`,
    );
    const box = el(p, "div", null, "v-scroll");
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    box.append(svg);
    const width = Math.max(500, maxDepth * 50);
    svg.setAttribute("width", width + 350);
    svg.setAttribute("height", tips * 22 + 20);
    function shape(tag, attrs) {
      const child = document.createElementNS(svg.namespaceURI, tag);
      for (const [key, v] of Object.entries(attrs)) child.setAttribute(key, v);
      svg.append(child);
      return child;
    }
    function draw(n, parent) {
      const x = 12 + (n.d * width) / maxDepth;
      if (parent)
        shape("path", {
          d: `M${parent.x} ${parent.y} V${n.y} H${x}`,
          stroke: "#618778",
          fill: "none",
        });
      for (const child of n.children) draw(child, { x, y: n.y });
      if (n.name) {
        const t = shape("text", {
          x: x + 5,
          y: n.y + (n.children.length ? -4 : 5),
          fill: "currentColor",
          "font-size": n.children.length ? 11 : 14,
        });
        t.textContent = clip(n.name, n.children.length ? 6 : 40);
      }
    }
    draw(root, null);
  }
  function mapView(p, lines) {
    let west = 180,
      east = -180,
      south = 90,
      north = -90,
      count = 0;
    for (const line of lines)
      for (const [x, y] of line) {
        west = Math.min(x, west);
        east = Math.max(x, east);
        south = Math.min(y, south);
        north = Math.max(y, north);
        count++;
      }
    hint(
      p,
      `${count} coordinates · Longitude ${west} to ${east} · Latitude ${south} to ${north} · Unprojected, north up. No map tiles.`,
    );
    const c = raster(p, 1000, 520, "Longitude and latitude plot"),
      ctx = c.getContext("2d");
    ctx.fillStyle = "#edf3ea";
    ctx.fillRect(0, 0, 1000, 520);
    ctx.strokeStyle = "#cfdbcf";
    for (let i = 0; i < 1000; i += 50) {
      ctx.beginPath();
      ctx.moveTo(i, 0);
      ctx.lineTo(i, 520);
      ctx.moveTo(0, i);
      ctx.lineTo(1000, i);
      ctx.stroke();
    }
    const scale = Math.min(
      940 / Math.max(east - west, 1e-12),
      460 / Math.max(north - south, 1e-12),
    );
    ctx.strokeStyle = "#154b3b";
    ctx.fillStyle = "#a44225";
    ctx.lineWidth = 2;
    for (const line of lines) {
      ctx.beginPath();
      line.forEach(([lon, lat], i) => {
        const x = 500 + (lon - (east + west) / 2) * scale,
          y = 260 - (lat - (north + south) / 2) * scale;
        if (line.length === 1) {
          ctx.arc(x, y, 4, 0, 2 * Math.PI);
          ctx.fill();
        } else if (!i) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();
    }
  }
  function xmlView(p, s, kml) {
    xmlGuard(s);
    const doc = new DOMParser().parseFromString(s, "application/xml");
    check(!doc.querySelector("parsererror"), "Cannot parse XML.");
    const root = doc.documentElement;
    if (kml || root.localName === "kml") {
      const coordinates = Array.from(
        doc.getElementsByTagNameNS("*", "coordinates"),
        (node) => {
          check(!node.children.length);
          return node.textContent
            .trim()
            .split(/\s+/)
            .map((point) => {
              const [x, y] = point.split(",");
              check(x && y);
              return [+x, +y];
            });
        },
      );
      mapView(p, paths({ type: "MultiLineString", coordinates }));
      source(p, s);
    } else {
      hint(
        p,
        `Root: ${clip(root.nodeName)} · ${doc.getElementsByTagName("*").length} elements`,
      );
      el(p, "pre", clip(s, 200000));
    }
  }
  async function tiff(bytes) {
    const tags = tiffTags(bytes),
      width = tags.t256[0],
      height = tags.t257[0],
      bits = tags.t258[0],
      stride = (width * (tags.t277?.[0] ?? 1) * bits) / 8,
      rows = tags.t278?.[0] ?? height;
    const data = new Uint8Array(stride * height);
    let cursor = 0;
    const compressed = (tags.t259?.[0] ?? 1) !== 1;
    check(
      !compressed || tags.t273.length <= 1024,
      "Too many compressed strips.",
    );
    for (const [i, offset] of tags.t273.entries()) {
      const strip = bytes.subarray(offset, offset + tags.t279[i]),
        end = Math.min(cursor + rows * stride, data.length);
      if (!compressed) {
        check(strip.length === end - cursor);
        data.set(strip, cursor);
        cursor = end;
        continue;
      }
      const reader = new Blob([strip])
        .stream()
        .pipeThrough(new DecompressionStream("deflate"))
        .getReader();
      try {
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          check(cursor + value.length <= end);
          data.set(value, cursor);
          cursor += value.length;
        }
        check(cursor === end);
      } finally {
        await reader.cancel().catch(() => {});
      }
    }
    // UTIF's 16-bit grayscale conversion expects little-endian black-is-zero.
    if (bits === 16) {
      for (let i = 0; i < data.length; i += 2) {
        const high = data[i + (bytes[0] === 73 ? 1 : 0)];
        data[i / 2] = tags.t262[0] === 0 ? 255 - high : high;
      }
      tags.t262 = [1];
      tags.t258 = [8];
    }
    const rgba = window.UTIF.toRGBA8({
      ...tags,
      width,
      height,
      data,
      isLE: bytes[0] === 73,
    });
    return createImageBitmap(
      new ImageData(
        new Uint8ClampedArray(rgba.buffer, rgba.byteOffset, rgba.length),
        width,
        height,
      ),
    );
  }
  async function imageView(p, bytes, file, kit, isTiff) {
    if (!isTiff) rasterHeader(bytes);
    const bitmap = isTiff
      ? await tiff(bytes)
      : await createImageBitmap(new Blob([bytes]));
    const { width, height } = bitmap;
    const controls = bar(p),
      label = input(controls, "Point label (optional)"),
      points = [];
    const undo = button(controls, "Undo point", () => {
        points.pop();
        draw();
      }),
      save = button(
        controls,
        "Save points as JSON",
        async () => {
          save.disabled = true;
          try {
            await kit.save(
              "annotations.json",
              marks(file, width, height, points),
              { source: file.name, action: "Point annotations" },
            );
            kit.notice("Annotations saved in the project.");
          } catch {
            kit.notice("Could not save annotations.");
          } finally {
            save.disabled = !points.length;
          }
        },
        "primary",
      );
    hint(
      p,
      `${width} × ${height} px${isTiff ? " · TIFF first image" : ""} · Click to mark a pixel. Coordinates start at (0, 0) in the upper left. Save before switching files.`,
    );
    let c, ctx, original;
    try {
      imageSize(width, height);
      c = raster(p, width, height, "Click image to add a point");
      c.className = "v-mark";
      ctx = c.getContext("2d");
      ctx.drawImage(bitmap, 0, 0);
      original = ctx.getImageData(0, 0, width, height);
    } finally {
      bitmap.close();
    }
    const list = el(p, "ol");
    function draw() {
      ctx.putImageData(original, 0, 0);
      undo.disabled = save.disabled = !points.length;
      list.replaceChildren();
      const r = Math.max(1, width / 115);
      points.forEach(({ x, y, label }, i) => {
        ctx.beginPath();
        ctx.arc(x + 0.5, y + 0.5, r, 0, Math.PI * 2);
        ctx.fillStyle = "#aa331c";
        ctx.fill();
        ctx.lineWidth = r / 5;
        ctx.strokeStyle = "white";
        ctx.stroke();
        ctx.fillStyle = "white";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.font = `bold ${r}px sans-serif`;
        ctx.fillText(i + 1, x + 0.5, y + 0.5);
        el(list, "li", `(${x}, ${y}) ${label}`);
      });
    }
    c.addEventListener("click", (ev) => {
      if (points.length >= 200) return kit.notice("Limit: 200 points.");
      const b = c.getBoundingClientRect();
      const pixel = (a, n) => Math.min(n - 1, Math.max(0, Math.floor(a * n)));
      points.push({
        x: pixel((ev.clientX - b.left) / b.width, width),
        y: pixel((ev.clientY - b.top) / b.height, height),
        label: label.value.trim(),
      });
      draw();
    });
    draw();
  }

  function rasterHeader(bytes) {
    const d = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
    const id = d.getUint32(0);
    if (id === 0x89504e47) return imageSize(d.getUint32(16), d.getUint32(20));
    if (id === 0x47494638)
      return imageSize(d.getUint16(6, true), d.getUint16(8, true));
    if (id === 0x52494646 && d.getUint32(8) === 0x57454250) {
      const kind = d.getUint32(12);
      if (kind === 0x56503858)
        return imageSize(
          1 + (d.getUint32(24, true) & 0xffffff),
          1 + (d.getUint32(26, true) >>> 8),
        );
      if (kind === 0x56503820)
        return imageSize(
          d.getUint16(26, true) & 16383,
          d.getUint16(28, true) & 16383,
        );
      if (kind === 0x5650384c) {
        const size = d.getUint32(21, true);
        return imageSize(1 + (size & 16383), 1 + ((size >>> 14) & 16383));
      }
    }
    if (d.getUint16(0) === 0xffd8) {
      let i = 2;
      while (i < bytes.length && bytes[i] === 255) {
        while (bytes[i] === 255) i++;
        const marker = bytes[i++];
        if ([192, 193, 194].includes(marker))
          return imageSize(d.getUint16(i + 5), d.getUint16(i + 3));
        const len = d.getUint16(i);
        check(len >= 2);
        i += len;
      }
    }
    check(false, "Unsupported raster image header.");
  }
  async function pdfView(p, bytes) {
    await window.pdfReady;
    check(window.pdfjsLib, "PDF renderer unavailable.");
    if (!p.isConnected) return;
    const controls = bar(p),
      prev = button(controls, "Previous page", () => paint(page - 1)),
      next = button(controls, "Next page", () => paint(page + 1)),
      status = el(controls, "span", null, "hint"),
      sheet = el(p, "div");
    let page = 1;
    async function paint(n) {
      page = n;
      let last = n;
      prev.disabled = next.disabled = true;
      status.textContent = "Rendering page…";
      sheet.replaceChildren();
      let task;
      try {
        task = window.pdfjsLib.getDocument({
          data: bytes.slice(),
          isEvalSupported: false,
          enableXfa: false,
          maxImageSize: 12000000,
          canvasMaxAreaInBytes: 48 * MiB,
          useWasm: false,
          isOffscreenCanvasSupported: false,
        });
        const doc = await task.promise;
        if (!p.isConnected) return;
        last = doc.numPages;
        const pdfPage = await doc.getPage(n),
          unit = pdfPage.getViewport({ scale: 1 }),
          viewport = pdfPage.getViewport({
            scale: Math.min(2, 1800 / Math.max(unit.width, unit.height)),
          });
        const w = Math.ceil(viewport.width),
          h = Math.ceil(viewport.height);
        imageSize(w, h);
        const c = raster(sheet, w, h, `PDF page ${n}`);
        await pdfPage.render({
          canvas: c,
          canvasContext: c.getContext("2d"),
          viewport,
          annotationMode: 0,
        }).promise;
        status.textContent = `Page ${page} of ${doc.numPages} · Static preview`;
      } catch {
        sheet.replaceChildren();
        status.textContent =
          "Could not render this page. Encrypted PDFs are not supported.";
      } finally {
        if (task) await task.destroy().catch(() => {});
        prev.disabled = n <= 1;
        next.disabled = n >= last;
      }
    }
    await paint(1);
  }
  async function h5View(p, bytes) {
    await window.h5Ready;
    const h = window.h5wasm;
    check(h, "HDF5 reader unavailable.");
    await h.ready;
    if (!p.isConnected) return;
    const name = `/preview-${crypto.randomUUID()}.h5`;
    h.FS.writeFile(name, bytes);
    let file;
    try {
      file = new h.File(name, "r");
      const keys = file.keys();
      check(keys.length <= 500, "Too many HDF5 root entries.");
      const rows = [];
      for (const key of keys) {
        const item = file.get(key);
        let type = "Other",
          info = "";
        if (item instanceof h.Group) {
          type = "Group";
          const fields = item.keys();
          info = `${fields.length} entries · ${fields
            .slice(0, 20)
            .map((s) => clip(s, 100))
            .join(", ")}${fields.length > 20 ? "…" : ""}`;
        } else if (item instanceof h.Dataset) {
          type = "Dataset";
          info = item.shape?.join(" × ") || "Scalar";
        }
        rows.push({ Name: key, Type: type, "Dimensions or fields": info });
      }
      hint(
        p,
        "HDF5 structure · Root datasets and first 20 names per group. No matrix values read.",
      );
      grid(p, rows);
    } finally {
      try {
        file?.close();
      } finally {
        h.FS.unlink(name);
      }
    }
  }
  async function preview(p, file, kit) {
    const ext = file.name.split(".").pop().toLowerCase();
    check(file.size <= 32 * MiB, "Preview limit: 32 MiB.");
    if (["csv", "tsv", "xlsx"].includes(ext)) {
      check(file.size <= 8 * MiB, "Table preview limit: 8 MiB.");
      if (ext === "xlsx") hint(p, "First worksheet only.");
      const rows = await kit.table(file.id);
      if (!p.isConnected) return;
      button(p, "Open in charts", () => kit.go("charts", file.id));
      grid(p, rows);
      return;
    }
    const bytes = await kit.read(file.id);
    if (!p.isConnected) return;
    check(bytes.length <= 32 * MiB, "Preview limit: 32 MiB.");
    if (["png", "jpg", "jpeg", "webp", "gif", "tiff", "tif"].includes(ext))
      return imageView(p, bytes, file, kit, ["tiff", "tif"].includes(ext));
    if (ext === "pdf") return pdfView(p, bytes);
    if (["h5ad", "hdf5", "h5"].includes(ext)) return h5View(p, bytes);
    if (ext === "zip") {
      hint(
        p,
        "Directory only · Sizes reported by the archive. No entries extracted.",
      );
      grid(p, zipIndex(bytes));
      return;
    }
    const text = [
      "json",
      "xml",
      "kml",
      "geojson",
      "nwk",
      "newick",
      "tree",
      "tre",
      "nh",
      "bib",
      "bibtex",
      "ris",
    ].includes(ext);
    if (text)
      check(bytes.length <= 4 * MiB, "Structured text preview limit: 4 MiB.");
    const s = new TextDecoder("utf-8", { fatal: text }).decode(
      text ? bytes : bytes.subarray(0, 200001),
    );
    if (ext === "xml" || ext === "kml") return xmlView(p, s, ext === "kml");
    if (ext === "json" || ext === "geojson") {
      const obj = JSON.parse(s);
      if (
        ext === "geojson" ||
        [
          "FeatureCollection",
          "GeometryCollection",
          "Feature",
          "Point",
          "MultiPoint",
          "LineString",
          "MultiLineString",
          "Polygon",
          "MultiPolygon",
        ].includes(obj?.type)
      ) {
        try {
          mapView(p, paths(obj));
          source(p, s);
          return;
        } catch (e) {
          hint(
            p,
            e instanceof PreviewError
              ? e.message
              : "Could not plot coordinates.",
          );
        }
      }
      hint(
        p,
        Array.isArray(obj)
          ? `${obj.length} array items`
          : obj && typeof obj === "object"
            ? `${Object.keys(obj).length} root keys`
            : "JSON value",
      );
      el(p, "pre", jsonPreview(s));
      return;
    }
    if (["nwk", "newick", "tree", "tre", "nh"].includes(ext)) {
      treeView(p, newick(s));
      source(p, s);
      return;
    }
    if (["bib", "bibtex", "ris"].includes(ext)) {
      grid(p, references(s, ext));
      source(p, s);
      return;
    }
    check(!s.includes("\0"), "No preview available for this binary format.");
    hint(p, "Plain text · First 200,000 characters at most.");
    el(p, "pre", clip(s, 200000));
  }
  window.FieldkitPages = window.FieldkitPages || {};
  window.FieldkitPages.viewers = async (root, kit) => {
    const controls = bar(root),
      select = el(controls, "select");
    select.setAttribute("aria-label", "Project file");
    const choose = button(
      controls,
      "Import files",
      async () => {
        choose.disabled = true;
        try {
          const added = await kit.choose();
          if (root.isConnected && added?.length) kit.go("viewers", added[0].id);
        } catch {
          kit.notice("Could not import files.");
        } finally {
          choose.disabled = false;
        }
      },
      "primary",
    );
    const files = kit.project.files;
    for (const f of files)
      el(select, "option", `${f.name} · ${f.size.toLocaleString()} B`).value =
        f.id;
    if (!files.length) {
      select.disabled = true;
      el(select, "option", "No project files");
      el(root, "h3", "Import a file for a local preview");
      hint(
        root,
        "Explore tables, JSON, XML, trees, references, maps and ZIP directories. Annotate images or inspect TIFF, PDF and H5AD files. Originals stay unchanged.",
      );
      return;
    }
    select.value = files.find((f) => f.id === kit.file?.id)?.id ?? files[0].id;
    const host = el(root, "div", null, "box");
    async function open() {
      const file = files.find((f) => f.id === select.value);
      if (!file) return;
      host.replaceChildren();
      const loading = hint(host, "Opening local preview…"),
        pane = el(host, "div");
      try {
        await preview(pane, file, kit);
      } catch (e) {
        pane.replaceChildren();
        hint(
          pane,
          e instanceof PreviewError
            ? e.message
            : "Could not open this preview. Check the format, size and file contents.",
        );
      } finally {
        loading.remove();
      }
    }
    select.addEventListener("change", () => kit.go("viewers", select.value));
    await open();
  };
})();
