(() => {
  "use strict";
  const kinds = {
    table: "Input table",
    filter: "Contains text",
    unique: "Keep first",
    count: "Count by value",
    map: "Map coordinates",
    gbif: "GBIF match",
    inat: "iNaturalist search",
  };
  const fields = {
    table: [],
    filter: ["column", "value"],
    unique: ["column"],
    count: ["column"],
    map: ["lat", "lon"],
    gbif: ["column"],
    inat: ["column"],
  };
  const online = {
    gbif: [
      "GBIF",
      ["name", "match", "rank", "status", "family", "confidence", "gbifID"],
    ],
    inat: ["iNaturalist API", ["name", "rank", "id", "common"]],
  };
  const demo = [
    { id: "1", name: "Quercus robur", lat: "51.51", lon: "-0.13" },
    { id: "1", name: "Quercus robur", lat: "51.51", lon: "-0.13" },
    { id: "2", name: "Acer campestre", lat: "48.86", lon: "2.35" },
    { id: "3", name: "Betula pendula", lat: "", lon: "10" },
  ];
  const example = {
    version: 1,
    name: "Survey sites",
    nodes: [
      { id: "in", type: "table" },
      { id: "records", type: "unique", from: "in", column: "id" },
      { id: "pins", type: "map", from: "records", lat: "lat", lon: "lon" },
    ],
  };
  function check(ok, msg = "Invalid workflow template.") {
    if (!ok) throw Error(msg);
  }
  const safe = (s) =>
    typeof s === "string" &&
    s.length <= 128 &&
    s.trim() &&
    !/[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(s);
  const column = (s) =>
    safe(s) && !["constructor", "prototype", "__proto__"].includes(s);
  const exact = (obj, keys) =>
    obj &&
    typeof obj === "object" &&
    !Array.isArray(obj) &&
    Object.keys(obj).length === keys.length &&
    keys.every((k) => Object.hasOwn(obj, k));
  function ordered(g) {
    check(
      exact(g, ["version", "name", "nodes"]) &&
        g.version === 1 &&
        safe(g.name) &&
        Array.isArray(g.nodes),
    );
    check(g.nodes.length > 0 && g.nodes.length <= 24, "Use 1–24 nodes.");
    const byId = new Map();
    for (const n of g.nodes) {
      check(
        n && typeof n.type === "string" && Object.hasOwn(fields, n.type),
        "Unknown step type.",
      );
      check(
        typeof n.id === "string" &&
          /^[a-zA-Z][a-zA-Z0-9_-]{0,31}$/.test(n.id) &&
          !byId.has(n.id),
        "Use unique step IDs.",
      );
      const params = fields[n.type];
      check(
        exact(n, [
          "id",
          "type",
          ...(n.type === "table" ? [] : ["from"]),
          ...params,
        ]),
        `Check fields on ${n.id}.`,
      );
      for (const k of params)
        check(
          k === "value" ? safe(n[k]) : column(n[k]),
          `Check ${k} on ${n.id}.`,
        );
      byId.set(n.id, n);
    }
    check(
      g.nodes.filter((n) => n.type === "table").length === 1,
      "Use exactly one table input.",
    );
    const result = [],
      seen = new Set();
    function visit(n) {
      check(n, "Missing input step.");
      if (result.includes(n)) return;
      check(!seen.has(n), "That connection would make a cycle.");
      seen.add(n);
      if (n.type !== "table") visit(byId.get(n.from));
      result.push(n);
    }
    g.nodes.forEach(visit);
    return result;
  }
  function parse(text) {
    check(
      typeof text === "string" && text.length <= 65536,
      "Template too large.",
    );
    let g;
    try {
      g = JSON.parse(text);
    } catch {
      throw Error("Paste a JSON object without markdown.");
    }
    ordered(g);
    return g;
  }
  function connect(g, id, from) {
    check(g.nodes.some((n) => n.id === id));
    const next = {
      ...g,
      nodes: g.nodes.map((n) => (n.id === id ? { ...n, from } : n)),
    };
    ordered(next);
    return next;
  }
  function validate(rows) {
    check(
      Array.isArray(rows) && rows.length > 0 && rows.length <= 20000,
      "Choose a table with 1–20,000 records.",
    );
    const keys = new Set();
    let size = 0;
    for (const r of rows) {
      check(
        r && typeof r === "object" && !Array.isArray(r),
        "Expected rows of named cells.",
      );
      for (const k of Object.keys(r)) {
        check(
          column(k) && typeof r[k] === "string",
          "Use simple column names and text cells.",
        );
        keys.add(k);
        size += k.length + r[k].length;
        check(
          keys.size <= 128 &&
            keys.size * rows.length <= 250000 &&
            size <= 8000000,
          "Table exceeds the workflow size limit.",
        );
      }
    }
    check(keys.size, "No columns found.");
    return [...keys];
  }
  function coord(value, max) {
    const s = value.trim();
    return (
      /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(s) && Math.abs(Number(s)) <= max
    );
  }
  const get = (r, k) => (Object.hasOwn(r, k) ? r[k] : "");
  async function step(n, { rows, keys }, io, active) {
    const has = (k) =>
      check(keys.includes(k), `No column “${k}”. Check the input preview.`);
    const available = (k) => check(!keys.includes(k), `Cannot overwrite ${k}.`);
    if (n.column) has(n.column);
    const val = (r) => get(r, n.column);
    switch (n.type) {
      case "filter": {
        const text = n.value.toLowerCase();
        return {
          rows: rows.filter((r) => val(r).toLowerCase().includes(text)),
        };
      }
      case "unique": {
        const seen = new Set();
        return {
          rows: rows.filter((r) => {
            const v = val(r);
            if (seen.has(v)) return false;
            seen.add(v);
            return true;
          }),
        };
      }
      case "count": {
        const groups = new Map();
        for (const r of rows) groups.set(val(r), (groups.get(val(r)) || 0) + 1);
        return {
          rows: Array.from(groups, ([v, count]) => ({
            [n.column]: v,
            [n.column === "count" ? "total" : "count"]: String(count),
          })),
        };
      }
      case "map": {
        has(n.lat);
        has(n.lon);
        check(n.lat !== n.lon, "Choose different coordinate columns.");
        if (n.lat !== "latitude") available("latitude");
        if (n.lon !== "longitude") available("longitude");
        const valid = rows.filter(
          (r) => coord(get(r, n.lat), 90) && coord(get(r, n.lon), 180),
        );
        return {
          rows: valid.map((r) => ({
            ...r,
            latitude: String(Number(r[n.lat])),
            longitude: String(Number(r[n.lon])),
          })),
          note: `Rows skipped for missing or invalid coordinates: ${rows.length - valid.length}.`,
        };
      }
      default: {
        const [name, properties] = online[n.type];
        for (const p of properties) available(n.type + "_" + p);
        const terms = [
          ...new Set(rows.map((r) => val(r).trim()).filter(Boolean)),
        ];
        check(
          terms.length > 0 && terms.length <= 5 && terms.every(safe),
          "Use 1–5 distinct public names, up to 128 characters each.",
        );
        check(
          (await io.approve?.(name, [...terms])) === true,
          "Not approved. No lookup sent for this step.",
        );
        const matches = new Map();
        for (const term of terms) {
          if (matches.size)
            await new Promise((resolve) => setTimeout(resolve, 1100));
          active();
          const data = await io.lookup(name, term);
          active();
          check(
            data &&
              !data.error &&
              (n.type === "inat"
                ? Array.isArray(data)
                : typeof data === "object" && !Array.isArray(data)),
            "Lookup failed.",
          );
          const match = n.type === "inat" ? data[0] : data;
          const result = {};
          for (const p of properties) {
            const value = String(match?.[p] ?? "");
            check(value.length <= 512, "Unexpected lookup result.");
            result[n.type + "_" + p] = value;
          }
          matches.set(term, result);
        }
        const blank = Object.fromEntries(
          properties.map((p) => [n.type + "_" + p, ""]),
        );
        return {
          rows: rows.map((r) => ({
            ...r,
            ...(matches.get(val(r).trim()) || blank),
          })),
          note: `${terms.length} names queried. ${n.type === "inat" ? "First candidate only. " : ""}Verify matches before use.`,
        };
      }
    }
  }
  async function run(graph, rows, io, previous = new Map()) {
    const nodes = ordered(graph);
    const inputKeys = validate(rows);
    const results = new Map();
    let cells = 0;
    function active() {
      check(!io.active || io.active(), "View closed.");
    }
    for (const n of nodes) {
      active();
      const parent = results.get(n.from);
      const old = previous.get(n.id);
      const signature = JSON.stringify(n);
      let result;
      if (parent && !parent.rows) result = { blocked: true };
      else if (
        old?.rows &&
        old.signature === signature &&
        old.parent === parent &&
        (parent || old.rows === rows)
      )
        result = old;
      else
        try {
          io.progress?.(n);
          const output = parent ? await step(n, parent, io, active) : { rows };
          check(
            output.rows.length,
            output.note || "No rows matched. Adjust this step.",
          );
          result = {
            ...output,
            signature,
            parent,
            keys: parent ? validate(output.rows) : inputKeys,
          };
        } catch (e) {
          active();
          result = { error: e.message || "Step failed." };
        }
      if (result.rows) {
        try {
          const count = result.keys.length * result.rows.length;
          check(
            cells + count <= 1500000,
            "Too many cached cells. Reduce the input or number of steps.",
          );
          cells += count;
        } catch (e) {
          result = { error: e.message };
        }
      }
      results.set(n.id, result);
    }
    active();
    return results;
  }
  function textRows(rows) {
    check(
      Array.isArray(rows) && rows.length <= 20000,
      "Choose a table of up to 20,000 records.",
    );
    let cells = 0;
    return rows.map((row) => {
      check(
        row && typeof row === "object" && !Array.isArray(row),
        "Expected rows of named cells.",
      );
      const keys = Object.keys(row);
      cells += keys.length;
      check(
        keys.length <= 128 && cells <= 250000,
        "Table exceeds the workflow size limit.",
      );
      return Object.fromEntries(
        keys.map((k) => {
          const v = row[k];
          check(
            v === null || ["string", "number", "boolean"].includes(typeof v),
            "Use flat JSON records.",
          );
          return [k, String(v ?? "")];
        }),
      );
    });
  }
  function csvRows(rows) {
    const keys = validate(rows);
    // Papa's formula guard escapes strings beginning with a minus sign.
    // Pass losslessly representable negatives as numbers, never expressions.
    return rows.map((row) =>
      Object.fromEntries(
        keys.map((k) => {
          const s = get(row, k);
          const num = s.startsWith("-") ? Number(s) : NaN;
          return [k, Number.isFinite(num) && String(num) === s ? num : s];
        }),
      ),
    );
  }
  if (typeof module !== "undefined")
    module.exports = { parse, run, example, demo, connect, textRows, csvRows };
  if (typeof window === "undefined") return;
  window.FieldkitPages = window.FieldkitPages || {};
  let instance = 0;
  window.FieldkitPages.flows = async (root, kit) => {
    const columnListId = "flow-columns-" + ++instance;
    let graph = structuredClone(example),
      selected = "pins",
      source = "",
      rows,
      cache = new Map(),
      results = new Map(),
      busy = false;
    const tables = () =>
      kit.project.files.filter(
        (f) =>
          /\.(csv|tsv|xlsx|json)$/i.test(f.name) &&
          !/\.flow\.json$/i.test(f.name),
      );
    if (tables().some((f) => f.id === kit.file?.id)) source = kit.file.id;
    if (kit.file?.name.endsWith(".flow.json")) {
      graph = parse(await kit.text(kit.file.id));
      selected = ordered(graph).at(-1).id;
    }
    const el = (tag, text, cls) => {
      const e = document.createElement(tag);
      if (text !== undefined) e.textContent = text;
      if (cls) e.className = cls;
      return e;
    };
    const stage = el("div"),
      status = el("div", "", "flow-status"),
      board = el("div", undefined, "flow-board"),
      inspector = el("div", undefined, "flow-inspector");
    status.setAttribute("role", "status");
    root.append(stage, status);
    const active = () => root.isConnected;
    const msg = (s) => {
      if (active()) status.textContent = s;
    };
    function button(label, fn, cls) {
      const b = el("button", label, cls);
      b.type = "button";
      b.addEventListener("click", async () => {
        if (busy || !active()) return;
        try {
          await fn();
        } catch (e) {
          msg(e.message);
        }
      });
      return b;
    }
    function group(...items) {
      const div = el("div", undefined, "controls");
      div.append(...items);
      return div;
    }
    function select(label, options, value) {
      const s = el("select");
      s.setAttribute("aria-label", label);
      for (const [id, text] of options) {
        const o = el("option", text);
        o.value = id;
        s.append(o);
      }
      s.value = value;
      return s;
    }
    function text(label, value, oninput, list) {
      const wrap = el("label", label),
        input = el("input");
      input.value = value;
      input.maxLength = 128;
      if (list) input.setAttribute("list", list);
      input.addEventListener("input", () => oninput(input.value));
      wrap.append(input);
      return wrap;
    }
    function approve(name, terms) {
      return new Promise((resolve) => {
        const d = el("dialog");
        const domain = name === "GBIF" ? "api.gbif.org" : "api.inaturalist.org";
        d.append(
          el("strong", `Send ${terms.length} public name(s) to ${domain}?`),
          el(
            "p",
            "One online query per name. No account or payment required by Fieldkit. Provider limits apply. Queries enter local history. Do not send private data.",
          ),
        );
        for (const term of terms) d.append(el("pre", JSON.stringify(term)));
        const cancel = el("button", "Cancel"),
          allow = el("button", "Approve and send", "primary");
        cancel.addEventListener("click", () => d.close());
        allow.addEventListener("click", () => d.close("yes"));
        d.append(group(cancel, allow));
        d.addEventListener(
          "close",
          () => {
            d.remove();
            resolve(active() && d.returnValue === "yes");
          },
          { once: true },
        );
        root.append(d);
        d.showModal();
      });
    }
    function invalidate(id) {
      results.delete(id);
      for (const n of graph.nodes) if (n.from === id) invalidate(n.id);
    }
    function reset(next) {
      graph = next;
      selected = ordered(graph).at(-1).id;
      cache = new Map();
      results = new Map();
      render();
      msg("Template loaded. Choose an input, review the steps and run.");
    }
    function refreshSource(id) {
      source = id;
      rows = undefined;
      results = new Map();
      cache = new Map();
      render();
      msg("Ready to run on the new input.");
    }
    function show(n) {
      selected = n.id;
      draw();
      inspect();
    }
    async function execute(retry) {
      ordered(graph);
      busy = true;
      stage.inert = true;
      msg("Reading input…");
      try {
        if (!rows || !retry)
          rows = source ? textRows(await kit.table(source)) : demo;
        results = await run(
          graph,
          rows,
          {
            active,
            approve,
            lookup: (name, term) => kit.lookup(name, term),
            progress: (n) => msg(`Running ${n.id} · ${kinds[n.type]}…`),
          },
          retry ? cache : new Map(),
        );
        cache = results;
        const failed = [...results].filter(([, r]) => r.error);
        selected = failed[0]?.[0] ?? ordered(graph).at(-1).id;
        await kit.log?.("Workflow run", {
          graph,
          input:
            kit.project.files.find((f) => f.id === source)?.sha256 ||
            "illustrative demo",
          failed: failed.map((pair) => pair[0]),
          steps: results.size,
        });
        render();
        msg(
          failed.length
            ? `${failed.length} step(s) failed. Inspect the marked nodes, then retry.`
            : `Finished ${results.size} steps. Select any node to inspect or save its rows.`,
        );
      } finally {
        busy = false;
        stage.inert = false;
      }
    }
    function draw() {
      const sourceNode = graph.nodes.find((n) => n.type === "table");
      function branch(n) {
        const area = el("div", undefined, "flow-branch");
        const card = button(kinds[n.type], () => show(n), "flow-card");
        card.setAttribute("aria-pressed", String(selected === n.id));
        const r = results.get(n.id);
        const state = r?.error
          ? "Failed"
          : r?.blocked
            ? "Blocked"
            : r?.rows
              ? `${r.rows.length} rows`
              : "Ready";
        card.prepend(el("small", n.id + (online[n.type] ? " · Online" : "")));
        card.append(el("span", state));
        if (r?.error) card.classList.add("flow-failed");
        area.append(card);
        const children = graph.nodes.filter((c) => c.from === n.id);
        if (children.length) {
          const links = el("div", undefined, "flow-links");
          links.append(...children.map(branch));
          area.append(links);
        }
        return area;
      }
      board.replaceChildren(branch(sourceNode));
    }
    const labels = {
      column: "Column",
      value: "Contains (ignore case)",
      lat: "Latitude column",
      lon: "Longitude column",
    };
    function inspect() {
      const n = graph.nodes.find((x) => x.id === selected),
        r = results.get(selected);
      inspector.replaceChildren(
        el("small", `Inspect · ${n.id}`),
        el("h3", kinds[n.type]),
      );
      if (n.from) {
        const from = select(
          "Connect from",
          graph.nodes
            .filter((x) => x.id !== selected)
            .map((x) => [x.id, `${x.id} · ${kinds[x.type]}`]),
          n.from,
        );
        inspector.append(
          group(
            el("span", "Connect from"),
            from,
            button("Connect", () => {
              graph = connect(graph, n.id, from.value);
              invalidate(n.id);
              show(n);
              msg(`Connected ${from.value} → ${n.id}.`);
            }),
          ),
        );
        const suggestions = el("datalist");
        suggestions.id = columnListId;
        for (const name of results.get(n.from)?.keys ?? []) {
          const option = el("option");
          option.value = name;
          suggestions.append(option);
        }
        inspector.append(suggestions);
        for (const key of fields[n.type])
          inspector.append(
            text(
              labels[key],
              n[key],
              (value) => {
                n[key] = value;
                invalidate(n.id);
                draw();
                preview.replaceChildren();
                msg("Settings changed. Run or retry to update results.");
              },
              key === "value" ? undefined : suggestions.id,
            ),
          );
        if (online[n.type])
          inspector.append(
            el(
              "p",
              "Requires approval for up to five distinct public names. Sends only trimmed names. Check candidate matches.",
              "hint",
            ),
          );
        if (n.type === "map")
          inspector.append(
            el(
              "p",
              "Decimal degrees only. Invalid coordinates are dropped; all other columns are retained.",
              "hint",
            ),
          );
        inspector.append(
          group(
            button("Remove step", () => {
              invalidate(n.id);
              graph.nodes = graph.nodes.filter((x) => x.id !== n.id);
              for (const child of graph.nodes)
                if (child.from === n.id) child.from = n.from;
              selected = n.from;
              render();
              msg("Removed step. Children now use its previous input.");
            }),
          ),
        );
      }
      const preview = el("div");
      inspector.append(preview);
      if (!r?.rows) {
        preview.append(
          el(
            "p",
            r?.error ||
              (r?.blocked
                ? "Blocked by an earlier failure."
                : "Run to preview this step."),
            r?.error ? "quiet" : "hint",
          ),
        );
        return;
      }
      const keys = r.keys;
      preview.append(
        el(
          "p",
          `${r.rows.length} rows · ${keys.length} columns. ${r.note || ""} Showing up to 20 rows; long cells shortened.`,
          "hint",
        ),
      );
      const scroller = el("div", undefined, "flow-scroll"),
        table = el("table"),
        head = el("tr");
      head.append(...keys.map((k) => el("th", k)));
      table.append(head);
      for (const row of r.rows.slice(0, 20)) {
        const tr = el("tr");
        for (const k of keys) tr.append(el("td", get(row, k).slice(0, 150)));
        table.append(tr);
      }
      scroller.append(table);
      const csv = () => kit.csv(csvRows(r.rows));
      const filename = n.id + (n.type === "map" ? "-map" : "") + ".csv";
      preview.append(
        group(
          button(
            "Save CSV",
            async () => {
              await kit.save(filename, csv(), {
                workflow: graph.name,
                step: n.id,
                input: source
                  ? kit.project.files.find((f) => f.id === source)?.sha256
                  : "demo",
              });
              if (active()) {
                render();
                msg(`Saved ${filename} to the project.`);
              }
            },
            "primary",
          ),
          button("Export CSV", () => kit.export(filename, csv())),
        ),
        scroller,
      );
    }
    function render() {
      if (!active()) return;
      const input = select(
        "Input table",
        [
          ["", "Demo · 4 sample observations"],
          ...tables().map((f) => [f.id, f.name]),
        ],
        source,
      );
      input.addEventListener("change", () => refreshSource(input.value));
      const files = select(
        "Project JSON",
        [
          ["", "Choose project JSON…"],
          ...kit.project.files
            .filter((f) => /\.json$/i.test(f.name))
            .map((f) => [f.id, f.name]),
        ],
        "",
      );
      const stringify = () => {
        ordered(graph);
        return JSON.stringify(graph, null, 2);
      };
      const filename = () =>
        (graph.name.replace(/[^a-zA-Z0-9_-]+/g, "-").slice(0, 60) ||
          "workflow") + ".flow.json";
      const share = el("details");
      share.append(el("summary", "Templates · Load, share or paste AI JSON"));
      const area = el("textarea");
      area.maxLength = 65536;
      area.rows = 10;
      area.setAttribute("aria-label", "Workflow JSON");
      area.placeholder =
        "Paste a workflow here. Loading replaces the current editor, not your project files.";
      share.append(
        el(
          "p",
          "Includes settings and filter text, not input files or results. Review before sharing. Loading replaces unsaved edits.",
          "hint",
        ),
        group(
          files,
          button("Load JSON", async () => {
            const f = kit.project.files.find((f) => f.id === files.value);
            check(f && f.size <= 262144, "Choose a small JSON template.");
            const g = parse(await kit.text(f.id));
            if (active()) reset(g);
          }),
          button("Export JSON", () => kit.export(filename(), stringify())),
        ),
        area,
        group(
          button("Show current JSON", () => {
            area.value = stringify();
          }),
          button("AI example", () => {
            area.value = JSON.stringify(example, null, 2);
          }),
          button("Load pasted JSON", () => reset(parse(area.value))),
          button("New workflow", () =>
            reset({
              version: 1,
              name: "Untitled",
              nodes: [{ id: "in", type: "table" }],
            }),
          ),
        ),
      );
      const types = select(
        "Step type",
        Object.keys(kinds)
          .filter((k) => k !== "table")
          .map((k) => [k, kinds[k] + (online[k] ? " · online" : "")]),
        "filter",
      );
      const layout = el("div", undefined, "flow-layout");
      layout.append(board, inspector);
      const top = group(
        text("Workflow name", graph.name, (value) => {
          graph.name = value;
        }),
        button("Save template", async () => {
          const saved = await kit.save(filename(), stringify(), {
            kind: "workflow",
          });
          if (active()) {
            render();
            msg(`Saved ${saved.name}. Open Templates to reuse it.`);
          }
        }),
      );
      const actions = group(
        el("span", "Input"),
        input,
        button("Import file", async () => {
          const added = await kit.choose();
          if (!active() || !added?.length) return;
          const f = added[0];
          if (/\.flow\.json$/i.test(f.name)) {
            render();
            msg("Choose the imported template under Templates.");
          } else refreshSource(f.id);
        }),
        button("Run workflow", () => execute(false), "primary"),
      );
      if (cache.size)
        actions.append(button("Retry unfinished", () => execute(true)));
      stage.replaceChildren(
        top,
        share,
        actions,
        el(
          "p",
          "Select a node to inspect it or add a branch. Change “Connect from” and press Connect to rewire a step.",
          "hint",
        ),
        group(
          types,
          button("+ Add after selected", () => {
            const type = types.value;
            let i = 1;
            while (graph.nodes.some((n) => n.id === type + i)) i++;
            const node = { id: type + i, type, from: selected };
            for (const k of fields[type])
              node[k] = {
                column: "name",
                value: "Quercus",
                lat: "lat",
                lon: "lon",
              }[k];
            const next = { ...graph, nodes: [...graph.nodes, node] };
            ordered(next);
            graph = next;
            show(node);
            msg(`Added ${node.id} after ${node.from}.`);
          }),
        ),
        layout,
      );
      draw();
      inspect();
    }
    render();
    stage.before(status);
  };
})();
