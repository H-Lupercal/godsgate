const test = require("node:test");
const assert = require("node:assert/strict");
const {
  newick,
  references,
  paths,
  zipIndex,
  filterRows,
  imageSize,
  tiffTags,
  xmlGuard,
  jsonPreview,
  marks,
} = require("../app/viewers.js");
test("sort numeric strings, search across fields, preserve source order", () => {
  const rows = [
    { name: "Oak", n: "10" },
    { name: "oak", n: "2" },
    { name: "Ash", n: "1" },
  ];
  assert.deepEqual(filterRows(rows, ["name", "n"], "OAK", "n", 1), [
    rows[1],
    rows[0],
  ]);
  assert.equal(rows[0].n, "10");
});
test("Newick topology, support and quoted delimiters", () => {
  const tree = newick("[&R] (('O''Brien, A':0.2,B:1e-3)95,C)Root;");
  assert.equal(tree.name, "Root");
  assert.equal(tree.children[0].name, "95");
  assert.equal(tree.children[0].children[0].name, "O'Brien, A");
  assert.throws(() => newick("(A,B;"));
  assert.throws(() => newick("(".repeat(200) + "A" + ")".repeat(200) + ";"));
});
test("bibliography summaries handle nested braces and multiple authors", () => {
  const [ref] = references(
    '@article{k, author={Lee, B}, title={An {ABC} study},year=2020,doi="10.1/2"}',
    "bib",
  );
  assert.equal(ref.Title, "An {ABC} study");
  assert.equal(ref.Year, "2020");
  assert.equal(ref.DOI, "10.1/2");
  const ris = references(
    "TY  - JOUR\r\nAU  - Lee\r\nAU  - Jones\r\nTI  - Report\r\nER  -\r\nTY  - BOOK\r\nT1  - Work",
    "ris",
  );
  assert.equal(ris.length, 2);
  assert.equal(ris[0].Authors, "Lee; Jones");
  assert.equal(ris[1].Title, "Work");
});
test("geometries preserve disjoint paths and reject invalid geographic coordinates", () => {
  assert.deepEqual(
    paths({
      type: "FeatureCollection",
      features: [
        {
          type: "Feature",
          geometry: {
            type: "MultiPoint",
            coordinates: [
              [1, 2, 3],
              [4, 5],
            ],
          },
        },
      ],
    }),
    [[[1, 2]], [[4, 5]]],
  );
  assert.throws(() => paths({ type: "Point", coordinates: [181, 2] }));
  assert.throws(() =>
    paths({ type: "LineString", coordinates: Array(50001).fill([1, 1]) }),
  );
});
test("ZIP reads central directory only, rejects malformed and oversized listing", () => {
  const zip = Buffer.from(
    "504b0304140000000000000000000000000000000000000000000100000061504b010214001400000000000000000000000000000000000000000001000000000000000000000000000000000061504b050600000000010001002f0000001f0000000000",
    "hex",
  );
  assert.equal(zipIndex(zip)[0].Name, "a");
  assert.throws(() => zipIndex(zip.subarray(1)));
  zip.writeUInt16LE(6000, zip.length - 12);
  assert.throws(() => zipIndex(zip));
});
test("raster limits and TIFF cycle resistance", () => {
  assert.throws(() => imageSize(0, 5));
  assert.throws(() => imageSize(5000, 5000));
  assert.throws(() =>
    tiffTags(Buffer.from("49492a0008000000000008000000", "hex")),
  );
});
test("reject DTDs and processing instructions, preserve JSON precision", () => {
  assert.throws(() => xmlGuard("<!DOCTYPE a><a/>"));
  assert.throws(() => xmlGuard('<?xml-stylesheet href="x"?><a/>'));
  xmlGuard('<?xml version="1.0"?><a/>');
  assert.match(jsonPreview('{"id":9007199254740993}'), /9007199254740993/);
});
test("annotation sidecar contains only image identity, dimensions and points", () => {
  assert.deepEqual(
    JSON.parse(
      marks({ sha256: "hash", id: "private" }, 20, 30, [
        { x: 2, y: 5, label: "point" },
      ]),
    ),
    {
      sha256: "hash",
      width: 20,
      height: 30,
      points: [{ x: 2, y: 5, label: "point" }],
    },
  );
});
test("image dimensions checked before decoding PNG, GIF, JPEG and WebP", () => {
  const { rasterHeader } = require("../app/viewers.js");
  for (const hex of [
    "89504e470d0a1a0a0000000d494844520000001000000020",
    "47494638396110002000",
    "ffd8ffe00002ffc0000b080020001001011100",
    "524946460000000057454250565038580a000000000000000f00001f0000",
  ])
    assert.doesNotThrow(() => rasterHeader(Buffer.from(hex, "hex")));
  assert.throws(
    () =>
      rasterHeader(
        Buffer.from("89504e470d0a1a0a0000000d49484452ffffffff00000020", "hex"),
      ),
    /megapixels/,
  );
  assert.throws(() => rasterHeader(Buffer.from("<svg><image/></svg>")));
});
test("TIFF accepts a bounded grayscale strip and rejects out of range offset", () => {
  const tags = [
    [256, 2],
    [257, 1],
    [258, 8],
    [259, 1],
    [262, 1],
    [273, 98],
    [279, 2],
  ];
  const b = Buffer.alloc(100);
  b.write("II");
  b.writeUInt16LE(42, 2);
  b.writeUInt32LE(8, 4);
  b.writeUInt16LE(tags.length, 8);
  tags.forEach(([key, value], i) => {
    const start = 10 + 12 * i;
    b.writeUInt16LE(key, start);
    b.writeUInt16LE(4, start + 2);
    b.writeUInt32LE(1, start + 4);
    b.writeUInt32LE(value, start + 8);
  });
  assert.deepEqual(tiffTags(b).t256, [2]);
  b.writeUInt32LE(99, 78);
  assert.throws(() => tiffTags(b));
});
test("viewer renders project table through kit and handles sorting, pagination, chooser and import", async () => {
  const { page, root } = renderer();
  const a = { name: "a.csv", size: 123, id: "a" },
    b = { name: "b.json", size: 15, id: "b" };
  const navigations = [];
  const rows = Array.from({ length: 50 }, (_, n) => ({
    value: String(50 - n),
    note: "<img onerror=alert(1)>",
  }));
  await page(root, {
    project: { files: [a, b] },
    file: a,
    table: async (id) => {
      assert.equal(id, a.id);
      return rows;
    },
    go: (...args) => navigations.push(args),
    choose: async () => [a],
  });
  assert.equal(root.all("td").length, 80);
  assert.equal(root.all("img").length, 0);
  assert.equal(root.all("td")[1].textContent, rows[0].note);
  root.all("th")[0].children[0].events.click();
  assert.equal(root.all("td")[0].textContent, "1");
  root
    .all("button")
    .find((n) => n.textContent === "Next")
    .events.click();
  assert.equal(root.all("td")[0].textContent, "41");
  const select = root.all("select")[0];
  select.value = "b";
  await select.events.change();
  await root
    .all("button")
    .find((n) => n.textContent === "Import files")
    .events.click();
  assert.deepEqual(navigations, [
    ["viewers", "b"],
    ["viewers", "a"],
  ]);
});
test("empty workspace shows import; malformed files and oversize tables fail locally", async () => {
  const { page, root } = renderer();
  await page(root, { project: { files: [] } });
  assert.equal(root.all("select")[0].disabled, true);
  for (const [name, size] of [
    ["bad.xml", 40],
    ["too-large.tsv", 10 * 1024 * 1024],
  ]) {
    root.replaceChildren();
    let reads = 0;
    await page(root, {
      project: { files: [{ name, size, id: "q" }] },
      read: async () => new TextEncoder().encode("<!DOCTYPE a><a/>"),
      table: async () => {
        reads++;
        return [];
      },
    });
    assert.equal(reads, 0);
    assert.match(root.all("p").at(-1).textContent, /DTD|limit/);
  }
});
test("PDF navigation releases each task and returns from an unreadable page", async () => {
  const pages = [];
  let closed = 0;
  const pdfjsLib = {
    getDocument(options) {
      assert.equal(options.isEvalSupported, false);
      return {
        destroy: async () => {
          closed++;
        },
        promise: Promise.resolve({
          numPages: 2,
          async getPage(page) {
            pages.push(page);
            if (page !== 1) throw new Error("Cannot render");
            return {
              getViewport: () => ({ width: 100, height: 150 }),
              render: () => ({ promise: Promise.resolve() }),
            };
          },
        }),
      };
    },
  };
  const { page, root } = renderer({ pdfjsLib });
  await page(root, {
    project: { files: [{ name: "journal.pdf", size: 2, id: "f" }] },
    read: async () => new Uint8Array([1, 2]),
  });
  const click = (label) =>
    root
      .all("button")
      .find((x) => x.textContent === label)
      .events.click();
  await click("Next page");
  await click("Previous page");
  assert.deepEqual(pages, [1, 2, 1]);
  assert.equal(closed, 3);
});
function renderer(window = {}) {
  const vm = require("node:vm"),
    fs = require("node:fs");
  class Element {
    constructor(tag) {
      this.tag = tag;
      this.value = "";
      this.children = [];
      this.events = {};
      this.isConnected = true;
    }
    all(tag) {
      return [
        ...(this.tag === tag ? [this] : []),
        ...this.children.flatMap((c) => c.all(tag)),
      ];
    }
    append(node) {
      this.children.push(node);
      node.parent = this;
    }
    remove() {
      this.parent.children = this.parent.children.filter((x) => x !== this);
    }
    replaceChildren() {
      this.children = [];
    }
    setAttribute(k, v) {
      this[k] = v;
    }
    addEventListener(k, fn) {
      this.events[k] = fn;
    }
    getContext() {
      return {};
    }
  }
  vm.runInNewContext(
    fs.readFileSync(require.resolve("../app/viewers.js"), "utf8"),
    {
      window,
      document: { createElement: (tag) => new Element(tag) },
      TextDecoder,
      clearTimeout,
      setTimeout,
    },
  );
  return { page: window.dyohelixPages.viewers, root: new Element("div") };
}
