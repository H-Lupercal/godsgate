// The optional Electron entry exercises the real page in a hidden, sandboxed window.
if (process.versions.electron) {
  const { app, BrowserWindow } = require("electron");
  const fs = require("node:fs");
  const path = require("node:path");
  app
    .whenReady()
    .then(async () => {
      const w = new BrowserWindow({
        show: false,
        webPreferences: { sandbox: true, backgroundThrottling: false },
      });
      await w.loadURL("about:blank");
      const readApp = (file) =>
        fs.readFileSync(path.join(__dirname, "../app", file), "utf8");
      await w.webContents.insertCSS(readApp("ui.css") + readApp("flows.css"));
      await w.webContents.executeJavaScript(readApp("flows.js"));
      async function smoke() {
        const root = document.createElement("div");
        root.className = "fk-page fk-flows";
        document.body.append(root);
        const saved = [];
        let sent = 0;
        await window.dyohelixPages.flows(root, {
          project: { files: saved },
          save: async (name, data) => {
            const f = {
              id: String(saved.length),
              name,
              size: data.length,
              data,
            };
            saved.push(f);
            return f;
          },
          text: (id) => saved[id].data,
          csv: JSON.stringify,
          lookup: async () => {
            sent++;
            return { name: "Oak" };
          },
        });
        const q = (s) => root.querySelector(s);
        const all = (s) => Array.from(root.querySelectorAll(s));
        const expect = (ok, note) => {
          if (!ok) throw Error(note + ": " + root.textContent);
        };
        const click = async (title) => {
          const b = all("button").find((b) => b.textContent === title);
          expect(b, title);
          const dialog = b.closest("dialog");
          const closed =
            dialog &&
            new Promise((resolve) =>
              dialog.addEventListener("close", resolve, { once: true }),
            );
          b.click();
          if (closed) await closed;
          await new Promise((r) => setTimeout(r, 0));
        };
        await click("Run workflow");
        expect(all("tr").length === 3, "demo results");
        expect(
          all("datalist option").some((o) => o.value === "lat"),
          "input column suggestions",
        );
        await click("Save CSV");
        expect(JSON.parse(saved[0].data)[0].longitude === -0.13, "CSV");
        await click("Save template");
        await click("New workflow");
        expect(all(".flow-card").length === 1, "reset");
        q('[aria-label="Project JSON"]').value = "1";
        await click("Load JSON");
        expect(all(".flow-card").length === 3, "load");
        await click("+ Add after selected");
        q('[aria-label="Connect from"]').value = "in";
        await click("Connect");
        expect(
          all(".flow-board>.flow-branch>.flow-links>.flow-branch").length === 2,
          "branch",
        );
        q('[aria-label="Step type"]').value = "gbif";
        await click("+ Add after selected");
        await click("Run workflow");
        expect(q("dialog[open]") && sent === 0, "consent");
        await click("Cancel");
        expect(sent === 0 && q(".flow-failed"), "cancel");
        await click("Retry unfinished");
        await click("Approve and send");
        expect(sent === 1 && !q(".flow-failed"), "retry");
        await click("Remove step");
        expect(all(".flow-card").length === 4, "remove");
        return "PASS: workflow editor, preview, save, reuse, connect, cancel, retry, remove";
      }
      console.log(
        await w.webContents.executeJavaScript("(" + smoke.toString() + ")()"),
      );
      app.exit(0);
    })
    .catch((error) => {
      console.error(error);
      app.exit(1);
    });
} else {
  registerTests(require("node:test"));
}
function registerTests(test) {
  const assert = require("node:assert/strict");
  const {
    parse,
    run,
    example,
    demo,
    connect,
    textRows,
    csvRows,
  } = require("../app/flows.js");
  test("JSON numbers and negative coordinates survive formula-safe CSV round trip", async () => {
    const Papa = require("papaparse");
    const rows = textRows([
      { x: -123.34, y: 0, note: "=1+1" },
      { x: 2, y: -0.01, ok: true, missing: null },
    ]);
    const pins = (await run(graph(map), rows, {})).get("pins").rows;
    const csv = Papa.unparse(csvRows(pins), { escapeFormulae: true });
    const { data } = Papa.parse(csv, { header: true });
    assert.equal(data[0].longitude, "-123.34");
    assert.equal(data[1].latitude, "-0.01");
    assert.equal(data[1].ok, "true");
    assert.equal(data[0].note, "'=1+1");
    assert.throws(() => textRows([{ x: { nested: true } }]));
  });
  const source = { id: "in", type: "table" };
  const graph = (...steps) => ({
    version: 1,
    name: "Survey",
    nodes: [source, ...steps],
  });
  const read = (g) => parse(JSON.stringify(g));
  const lookup = { id: "names", type: "gbif", from: "in", column: "name" };
  const map = { id: "pins", type: "map", from: "in", lat: "y", lon: "x" };
  test("lookup controls reject invisible characters and malformed results; empty iNaturalist search leaves blanks", async () => {
    let approvals = 0;
    const io = {
      approve: () => {
        approvals++;
        return true;
      },
      lookup: () => [],
    };
    const g = graph({ ...lookup, type: "inat" });
    const hidden = await run(g, [{ name: "Oak\u200bsecret" }], io);
    assert.ok(hidden.get("names").error);
    assert.equal(approvals, 0);
    const empty = await run(g, [{ name: "Oak" }], io);
    assert.equal(empty.get("names").rows[0].inat_name, "");
    const malformed = await run(g, [{ name: "Oak" }], {
      ...io,
      lookup: () => ({ error: "bad" }),
    });
    assert.ok(malformed.get("names").error);
  });
  test("an empty branch does not block parallel output or overwrite grouping keys", async () => {
    const g = graph(
      {
        id: "none",
        type: "filter",
        from: "in",
        column: "count",
        value: "unmatched",
      },
      { id: "summary", type: "count", from: "in", column: "count" },
    );
    const r = await run(g, [{ count: "rare" }, { count: "rare" }], {});
    assert.match(r.get("none").error, /No rows/);
    assert.deepEqual(r.get("summary").rows, [{ count: "rare", total: "2" }]);
  });
  test("portable example runs offline and returns intermediates", async () => {
    const g = read(example);
    const results = await run(g, demo, {});
    assert.equal(results.get("in").rows.length, demo.length);
    const pins = results.get("pins").rows;
    assert.equal(pins.length, 2);
    assert.ok(pins.every((r) => r.latitude && r.longitude));
    assert.deepEqual(g, example);
  });
  test("reject unsupported fields, executable instructions, invalid references, cycles and oversized templates", () => {
    for (const g of [
      {},
      { ...graph(), version: 2 },
      { ...graph(), fileId: "private" },
      graph(source),
      graph({ ...lookup, type: "shell" }),
      graph({ ...lookup, type: "constructor" }),
      graph({ ...lookup, approved: true }),
      graph({ ...lookup, from: "missing" }),
      graph({ ...map, from: "names" }, { ...lookup, from: "pins" }),
      graph({ ...lookup, column: "__proto__" }),
      graph({ ...lookup, column: "x".repeat(200) }),
      graph(...Array.from({ length: 24 }, (_, i) => ({ ...map, id: "a" + i }))),
    ])
      assert.throws(() => read(g));
    assert.throws(() => parse(" ".repeat(65537)));
    assert.throws(() => parse("{"));
  });
  test("connect branches without changing the original and reject cycle", () => {
    const g = graph(map, lookup);
    const next = connect(g, "pins", "names");
    assert.equal(next.nodes[1].from, "names");
    assert.equal(g.nodes[1].from, "in");
    assert.throws(() => connect(next, "names", "pins"));
  });
  test("topological filtering, deduplication and grouped counts preserve input", async () => {
    const g = graph(
      { id: "count", from: "clean", type: "count", column: "name" },
      { id: "clean", type: "unique", from: "filter", column: "id" },
      {
        id: "filter",
        type: "filter",
        from: "in",
        column: "place",
        value: "Oak",
      },
    );
    const rows = [
      { id: "1", name: "a", place: "oak ridge" },
      { id: "1", name: "b", place: "oak" },
      { id: "2", name: "a", place: "Oak" },
      { id: "3", name: "d", place: "x" },
    ];
    const result = await run(g, rows, {});
    assert.deepEqual(result.get("count").rows, [{ name: "a", count: "2" }]);
    assert.equal(rows.length, 4);
  });
  test("map validates decimal coordinates including zero and bounds, refuses overwrite", async () => {
    const rows = [
      ["-90", "180"],
      ["0", "0"],
      ["90.1", "2"],
      ["1", "-181"],
      ["0x23", "0"],
      ["1", ""],
      ["3", "5deg"],
    ].map(([y, x]) => ({ y, x }));
    const r = (await run(graph(map), rows, {})).get("pins");
    assert.equal(r.rows.length, 2);
    assert.equal(r.rows[0].latitude, "-90");
    assert.equal(r.rows[1].longitude, "0");
    assert.match(r.note, /5/);
    assert.match(
      (await run(graph(map), [{ x: "1", y: "2", latitude: "3" }], {})).get(
        "pins",
      ).error,
      /overwrite/,
    );
  });
  test("failed node blocks descendants only; retry reuses success and invalidates edited descendants", async () => {
    const g = graph(
      lookup,
      { ...map, from: "names" },
      { id: "side", from: "in", type: "unique", column: "name" },
    );
    const rows = [{ name: "A", x: "0", y: "2" }];
    let calls = 0;
    const io = {
      approve: async () => true,
      lookup: async () => {
        if (++calls === 1) throw Error("offline");
        return { name: "A", confidence: 0 };
      },
    };
    const first = await run(g, rows, io);
    assert.match(first.get("names").error, /offline/);
    assert.ok(first.get("pins").blocked);
    assert.ok(first.get("side").rows);
    const retry = await run(g, rows, io, first);
    assert.equal(retry.get("pins").rows[0].gbif_confidence, "0");
    assert.equal(retry.get("side"), first.get("side"));
    const edited = await run(
      graph(lookup, { ...map, lat: "missing", from: "names" }),
      rows,
      io,
      retry,
    );
    assert.match(edited.get("pins").error, /missing/);
    assert.equal(calls, 2);
    await run(graph(lookup), [{ name: "B" }], io, edited);
    assert.equal(calls, 3);
  });
  test("no implicit lookup, exact consent scope, unique nonempty names only", async () => {
    const rows = [
      { name: " Oak ", private: "secret" },
      { name: "Oak" },
      { name: "" },
    ];
    let calls = 0;
    const io = {
      lookup: async (name, text) => {
        calls++;
        assert.equal(name, "iNaturalist API");
        assert.equal(text, "Oak");
        return [{ name: "Quercus", id: 42 }];
      },
    };
    const g = graph({ ...lookup, type: "inat" });
    for (const answer of [undefined, false, "yes"]) {
      const r = await run(g, rows, { ...io, approve: () => answer });
      assert.ok(r.get("names").error);
      assert.equal(calls, 0);
    }
    const r = await run(g, rows, {
      ...io,
      approve: (name, terms) => {
        assert.equal(name, "iNaturalist API");
        assert.deepEqual(terms, ["Oak"]);
        return true;
      },
    });
    assert.equal(calls, 1);
    assert.equal(r.get("names").rows[1].inat_id, "42");
    assert.equal(r.get("names").rows[2].inat_id, "");
  });
  test("lookup limits and unsafe inputs stop before approval", async () => {
    let requested = false;
    const io = {
      approve: () => {
        requested = true;
        return true;
      },
    };
    for (const rows of [
      Array.from({ length: 6 }, (_, i) => ({ name: "Oak " + i })),
      [{ name: "x".repeat(301) }],
      [{ name: "a\nb" }],
      [{ name: "Oak", gbif_name: "existing" }],
    ])
      assert.ok((await run(graph(lookup), rows, io)).get("names").error);
    assert.equal(requested, false);
  });
  test("invalid tables and detached views stop execution", async () => {
    for (const rows of [
      [],
      [null],
      Array(20001).fill({ name: "x" }),
      [{ name: {} }],
      JSON.parse('[{"__proto__":"x"}]'),
    ])
      await assert.rejects(run(graph(), rows, {}));
    let sent = false;
    let live = true;
    await assert.rejects(
      run(graph(lookup), [{ name: "a" }], {
        active: () => live,
        approve: () => {
          live = false;
          return true;
        },
        lookup: () => {
          sent = true;
        },
      }),
    );
    assert.equal(sent, false);
  });
}
