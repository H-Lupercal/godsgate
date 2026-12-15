if (process.versions.electron) {
  smoke().catch((e) => {
    console.error(e);
    require("electron").app.exit(1);
  });
} else {
  const assert = require("node:assert/strict");
  const test = require("node:test");
  const { prepare, example, types, ticks } = require("../app/charts.js");
  const rows = [
    { a: "1", b: "2", c: "S" },
    { a: "2", b: "4", c: "S" },
    { a: "3", b: "6", c: "N" },
    { a: " ", b: "0", c: "S" },
  ];
  function plot(type, extra = {}, data = rows) {
    return prepare(data, {
      type,
      x: "a",
      y: "b",
      group: "c",
      features: ["a", "b"],
      bins: 2,
      ...extra,
    });
  }
  test("scatter ignores blank and nondecimal values, keeps source indexes", () => {
    assert.deepEqual(
      plot("Scatter", {}, [...rows, { a: "0xff", b: "0" }]).data.map(
        (p) => p.row,
      ),
      [1, 2, 3],
    );
  });
  test("geographic coordinates have inclusive bounds", () =>
    assert.equal(
      plot("Geographic", {}, [
        { a: 180, b: -90 },
        { a: -181, b: 30 },
        { a: 0, b: 91 },
      ]).used,
      1,
    ));
  test("histogram includes upper endpoint and handles constants", () => {
    assert.deepEqual(
      plot("Histogram").data.map((p) => p.count),
      [1, 2],
    );
    assert.equal(plot("Histogram", {}, rows.slice(0, 1)).data.length, 1);
  });
  test("grouped quartiles use linear interpolation", () => {
    for (const type of ["Box", "Violin"]) {
      const p = plot(type, {}, rows.slice(0, 3)).data[0];
      assert.deepEqual(
        [p.min, p.q1, p.median, p.q3, p.max],
        [2, 2.5, 3, 3.5, 4],
      );
    }
  });
  test("heatmap averages repeated pairs", () =>
    assert.deepEqual(plot("Heatmap", { x: "c", y: "c", value: "b" }).data[0], {
      x: "S",
      y: "S",
      mean: 2,
      count: 3,
    }));
  test("PCA standardizes complete cases; constant features rejected", () => {
    const p = plot("PCA");
    assert.ok(Math.abs(p.variance[0] - 1) < 1e-10);
    assert.ok(Math.abs(Math.abs(p.data[0].x) - Math.SQRT2) < 1e-10);
    assert.equal(p.used, 3);
    assert.throws(
      () =>
        plot("PCA", {}, [
          { a: 1, b: 1 },
          { a: 2, b: 1 },
          { a: 3, b: 1 },
        ]),
      /constant/i,
    );
  });
  test("network retains repeated edges and loops", () => {
    const p = plot("Network", { x: "c", y: "c" });
    assert.equal(p.used, 4);
    assert.deepEqual(p.nodes, ["S", "N"]);
  });
  test("example supports all eight views", () => {
    assert.equal(types.length, 8);
    for (const type of types)
      assert.ok(prepare(example(), { type }).used > 0, type);
  });

  test("PCA fractions match independent correlation eigenvalues, scores uncorrelated", () => {
    const p = plot(
      "PCA",
      { group: "", features: ["a", "b", "c"] },
      [
        [1, 0, 0],
        [2, 4, 2],
        [2, 5, 1],
        [3, 4, 3],
        [0, -1, 5],
      ].map(([a, b, c]) => ({ a, b, c })),
    );
    assert.ok(Math.abs(p.variance[0] - 0.68342525) < 1e-8);
    assert.ok(Math.abs(p.variance[1] - 0.27542226) < 1e-8);
    assert.ok(Math.abs(p.data.reduce((sum, v) => sum + v.x * v.y, 0)) < 1e-10);
  });
  test("nested JSON and tiny underflows do not turn into observations", () => {
    assert.equal(
      plot("Scatter", {}, [
        { a: [1], b: 1 },
        { a: "1e-500", b: 1 },
        { a: 0, b: 1 },
      ]).used,
      1,
    );
  });
  test("axis tick marks use readable steps within bounds", () => {
    assert.deepEqual(ticks(17.88, 72.12), [20, 30, 40, 50, 60, 70]);
    assert.deepEqual(ticks(-0.2, 0.2), [-0.2, -0.1, 0, 0.1, 0.2]);
    assert.deepEqual(ticks(0, 2, true), [0, 1, 2]);
  });
  test("limits and invalid data fail explicitly", () => {
    assert.throws(
      () => plot("Scatter", {}, Array(10001).fill(rows[0])),
      /10,?000/,
    );
    assert.throws(() => plot("Scatter", {}, [{}]), /valid/i);
    assert.throws(
      () =>
        plot(
          "Network",
          {},
          Array.from({ length: 200 }, (_, a) => ({ a, b: 1 })),
        ),
      /nodes/i,
    );
  });
}

async function exerciseStudio() {
  const root = document.querySelector(".fk-charts"),
    q = (s) => root.querySelector(s),
    outputs = [],
    errors = [];
  const file = { id: "private-id", name: "fixture.csv" },
    saved = [];
  const kit = {
    project: { files: [file] },
    file,
    table: async () =>
      Papa.parse("A,B,Habitat\n1,2,North\n3,4,South\n,2,North", {
        header: true,
      }).data,
    save: async (...args) => saved.push(args),
    csv: (rows) => Papa.unparse(rows, { escapeFormulae: true }),
    notice: (m) => errors.push(m),
    export: (name, data) =>
      outputs.push([
        name,
        typeof data === "string"
          ? data.slice(0, 30)
          : Array.from(data.slice(0, 8)),
      ]),
  };
  await window.dyohelixPages.charts(root, kit);
  if (
    !q(".chart-status").textContent.includes("2 rows used") ||
    !q(".chart-status").textContent.includes("1 skipped")
  )
    throw Error("Project table not rendered");
  const title = q(".chart-settings input");
  title.value = "<script>Test</script>";
  title.dispatchEvent(new Event("input"));
  q(".chart-actions button").click();
  await Promise.resolve();
  if (
    saved.length !== 1 ||
    saved[0][0] !== "scatter.svg" ||
    saved[0][1].includes("private-id") ||
    !saved[0][1].includes("&lt;script&gt;Test&lt;/script&gt;") ||
    saved[0][2].observations !== 2
  )
    throw Error("Project save or SVG escaping failed");
  errors.length = 0;
  const source = q(".chart-source select");
  source.value = "";
  source.dispatchEvent(new Event("change"));
  const buttons = [...root.querySelectorAll(".chart-types button")],
    counts = [];
  for (const b of buttons) {
    b.click();
    const svg = q("svg");
    if (!svg || /NaN|Infinity/.test(svg.outerHTML))
      throw Error(b.textContent + " failed: " + root.innerText);
    counts.push([b.textContent, svg.querySelectorAll("title").length]);
  }
  buttons[0].click();
  q(".chart-tools input").value = "Edge <test> & note";
  const svg = q("svg"),
    box = svg.getBoundingClientRect();
  svg.dispatchEvent(
    new MouseEvent("click", {
      clientX: box.x + box.width / 2,
      clientY: box.y + box.height / 2,
    }),
  );
  if (!q("svg").textContent.includes("Edge <test> & note"))
    throw Error("annotation missing");
  q("svg text:last-child").dispatchEvent(
    new MouseEvent("click", { bubbles: true }),
  );
  if (
    q(".chart-tools input").value !== "Edge <test> & note" ||
    q("svg").textContent.includes("Edge <test> & note")
  )
    throw Error("Note not picked up");
  q("svg").dispatchEvent(
    new MouseEvent("click", { clientX: box.x + 100, clientY: box.y + 110 }),
  );
  for (const value of ["svg", "csv", "png"]) {
    q(".chart-actions select").value = value;
    q(".chart-actions button:nth-of-type(2)").click();
  }
  for (let i = 0; i < 100 && outputs.length < 3 && !errors.length; i++)
    await new Promise((r) => setTimeout(r, 20));
  return { counts, outputs, errors, width: box.width };
}

// Run this file directly with Electron under a virtual display for the renderer check.
async function smoke() {
  const assert = require("node:assert/strict");
  const { app, BrowserWindow } = require("electron");
  const fs = require("node:fs"),
    path = require("node:path");
  app.setPath(
    "userData",
    fs.mkdtempSync(path.join(require("node:os").tmpdir(), "charts-test-")),
  );
  app.disableHardwareAcceleration();
  await app.whenReady();
  const win = new BrowserWindow({
    show: false,
    width: 1250,
    height: 850,
    webPreferences: { sandbox: true, contextIsolation: true },
  });
  const web = win.webContents;
  await win.loadURL(
    "data:text/html," +
      encodeURIComponent(
        '<!doctype html><body><nav>Should not print</nav><main><header>Hidden header</header><div class="fk-page fk-charts"></div></main>',
      ),
  );
  for (const file of ["ui.css", "charts.css"])
    await web.insertCSS(
      fs.readFileSync(path.join(__dirname, "../app", file), "utf8"),
    );
  await web.executeJavaScript(
    fs.readFileSync(path.join(__dirname, "../app/charts.js"), "utf8"),
  );
  await web.executeJavaScript(
    fs.readFileSync(require.resolve("papaparse"), "utf8"),
  );
  const result = await web.executeJavaScript(
    `(${exerciseStudio.toString()})()`,
  );
  if (process.env.CHARTS_PREVIEW === "1") {
    const shot = await web.capturePage();
    fs.writeFileSync(
      path.join(app.getPath("userData"), "preview.png"),
      shot.toPNG(),
    );
    console.log(app.getPath("userData"));
  }
  console.log(result);
  assert.match(result.outputs[1][1], /^row,x,y,group/);
  assert.equal(result.counts.length, 8);
  assert.ok(result.counts.every(([, n]) => n > 0));
  assert.deepEqual(result.errors, []);
  assert.equal(result.outputs.length, 3);
  assert.deepEqual(result.outputs[2][1], [137, 80, 78, 71, 13, 10, 26, 10]);
  const pdf = await web.printToPDF({ printBackground: true });
  assert.equal(pdf.subarray(0, 4).toString(), "%PDF");
  const text = require("node:child_process").spawnSync(
    "pdftotext",
    ["-", "-"],
    { input: pdf, encoding: "utf8" },
  );
  if (text.status === 0) {
    assert.match(text.stdout, /Width by Height/);
    assert.doesNotMatch(
      text.stdout,
      /Should not print|Hidden header|Save to project/,
    );
  }
  console.log("Print PDF bytes:", pdf.length);
  app.quit();
}
