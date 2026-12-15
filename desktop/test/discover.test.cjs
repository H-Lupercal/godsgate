const test = require("node:test");
const assert = require("node:assert/strict");
const { catalog, actions } = require("../app/core.cjs");
const { rank, profile, matches } = require("../app/discover.js");
const vm = require("node:vm");
const fs = require("node:fs");

test("offline means built-in, with no network candidates and no unrelated results", () => {
  assert.deepEqual(
    rank("offline", catalog).map((t) => t.name),
    ["Specimen palette", "Leaf mask"],
  );
  assert.deepEqual(rank("look up DOI offline", catalog), []);
  assert.equal(rank("find papers", catalog)[0].name, "OpenAlex");
  assert.equal(rank("find references", catalog)[0].name, "Zotero");
  assert.deepEqual(
    rank("map sightings", catalog)
      .slice(0, 3)
      .map((t) => t.name),
    ["QGIS", "eBird"],
  );
});

test("classic script exposes the ranker, compares across searches and opens extension details only on click", async () => {
  class Element {
    constructor(tag) {
      this.tag = tag;
      this.children = [];
      this.isConnected = true;
      this.value = "";
    }
    append(...nodes) {
      this.children.push(...nodes);
    }
    replaceChildren() {
      this.children = [];
    }
    setAttribute(k, v) {
      this[k] = v;
    }
    addEventListener(k, v) {
      this[k] = v;
    }
    all() {
      return [
        this,
        ...this.children.flatMap((c) => (c instanceof Element ? c.all() : [])),
      ];
    }
  }
  const root = new Element("div");
  const window = {};
  vm.runInNewContext(
    fs.readFileSync(require.resolve("../app/discover.js"), "utf8"),
    { window, document: { createElement: (tag) => new Element(tag) } },
  );
  assert.equal(window.fieldkitRank("gbif", catalog)[0].name, "GBIF");
  const opened = [];
  const ext = { name: "Field Notes", use: "Record sightings", area: "Ecology" };
  await window.FieldkitPages.discover(root, {
    catalog,
    actions,
    tools: () => [ext],
    file: { name: "x.pdf" },
    open: (name) => opened.push(name),
  });
  const get = (label) => root.all().find((n) => n.textContent === label);
  const search = root.all().find((n) => n.type === "search");
  assert.ok(get("Docling"));
  get("Compare").click();
  search.value = "Field Notes";
  search.input();
  get("Compare").click();
  assert.ok(get("Compare tools · 2 of 3 selected"));
  assert.deepEqual(opened, []);
  root
    .all()
    .find((n) => n.tag === "article")
    .all()
    .find((n) => n.textContent === "Open details")
    .click();
  assert.deepEqual(opened, ["Field Notes"]);
  get("Remove").click();
  assert.ok(get("Compare tools · 1 of 3 selected"));
});

test("tasks lead to relevant catalog objects without changing the catalog", () => {
  const original = catalog.slice();
  for (const [query, name] of [
    ["How do I measure the area of a leaf in a photo?", "ImageJ"],
    ["identify a flower from my picture", "Pl@ntNet Identify"],
    ["map my sightings", "QGIS"],
    ["which bird is singing in my recording?", "BirdNET Analyzer"],
    ["check a scientific name", "GBIF"],
    ["extract tables from a PDF", "Docling"],
    ["find papers by topic", "OpenAlex"],
    ["resolve a DOI", "Crossref"],
    ["separate leaf pixels offline", "Leaf mask"],
    ["dominant colours in a picture", "Specimen palette"],
    ["Biohub benchmarks", "Biohub Benchmarks"],
    ["Broad Institute heatmap", "Morpheus"],
  ])
    assert.equal(
      rank(query, catalog)[0],
      catalog.find((t) => t.name === name),
      query,
    );
  assert.deepEqual(catalog, original);
});

test("unknown tasks do not invent suggestions; exact extension names beat loose matches", () => {
  const extension = {
    name: "Field Notes",
    area: "Mapping",
    use: "Plot sightings",
  };
  const tools = [...catalog, extension];
  assert.equal(rank("FIELD NOTES", tools)[0], extension);
  assert.ok(rank("map sightings", tools).includes(extension));
  const reader = { name: "Reading Room", use: "Collect papers" };
  assert.ok(rank("papers", [...tools, reader]).includes(reader));
  assert.deepEqual(rank("zzzzq", tools), []);
  assert.deepEqual(rank("   ", tools), []);
  assert.deepEqual(rank("map", null), []);
});

test("metadata suggestions and reasons do not override unrelated explicit searches", () => {
  const file = profile({ name: "private.PDF" });
  assert.equal(matches("", catalog, file)[0].tool.name, "Docling");
  assert.ok(matches("", catalog, file)[0].why.includes("PDF"));
  assert.equal(matches("GBIF", catalog, file)[0].tool.name, "GBIF");
  assert.deepEqual(matches("zzzzq", catalog, file), []);
  assert.equal(profile({ name: "data.unknown" }), null);
  assert.equal(
    matches("", catalog, profile({ name: "data.csv" }))[0].tool.name,
    "Orange Data Mining",
  );
  assert.equal(
    matches("", catalog, profile({ kind: "image" }))[0].tool.name,
    "Specimen palette",
  );
});
