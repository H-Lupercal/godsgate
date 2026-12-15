const test = require("node:test");
test("abstract provenance follows enrichment, not the first provider", () => {
  const [r] = merge(
    [],
    [
      { title: "Oak", source: "PubMed" },
      { title: "Oak", abstract: "Summer canopy", source: "Europe PMC" },
    ],
  );
  assert.equal(r.abstractSource, "Europe PMC");
  assert.equal(merge([], [r])[0].abstractSource, "Europe PMC");
});
test("fail closed on retractions, mismatches and oversized responses", async (t) => {
  const info = { pmcid: "PMC3", pdf_url: "unused", is_pmc_openaccess: true };
  const responses = [
    Response.json({ ...info, is_retracted: true }),
    Response.json({ ...info, pmcid: "PMC4" }),
    Response.json(info),
    new Response("%PDF-1.6", { headers: { "content-length": "50000000" } }),
  ];
  t.mock.method(globalThis, "fetch", async () => responses.shift());
  for (let i = 0; i < 3; i++) assert.ok((await handle("pdf", ["PMC3"])).error);
  assert.equal(responses.length, 0);
});
const assert = require("node:assert/strict");
const {
  parse,
  serialize,
  merge,
  passages,
  extractPDF,
} = require("../app/papers.js");
const { handle } = require("../app/papers.cjs");
const ris = `TY  - JOUR\nAU  - Green, A\nAU  - Brown, B\nTI  - Oaks & birds\nPY  - 2021/05\nDO  - https://doi.org/10.1234/Oak\nAB  - Green canopy\nacross sites\nER  - `;
test("RIS and BibTeX round trip with nested braces, escaped punctuation and repeated authors", () => {
  const [r] = parse(ris);
  assert.equal(r.abstract, "Green canopy across sites");
  assert.equal(r.year, "2021");
  assert.equal(r.doi, "10.1234/Oak");
  for (const fmt of ["bib", "ris"]) {
    let [s] = parse(serialize([r], fmt));
    for (const k of ["title", "authors", "doi", "year", "abstract"])
      assert.deepEqual(s[k], r[k]);
  }
  const [b] = parse(
    '@article{A, title={The {Red} Oak, 20\\%}, author="Green, A and Doe, J",year=2018}',
  );
  assert.equal(b.title, "The Red Oak, 20%");
  assert.equal(b.authors.length, 2);
  assert.equal(b.year, "2018");
});
test("bounded import, DOI deduplication and enrichment", () => {
  const [r] = parse(ris);
  const all = merge(
    [r],
    [{ title: "Oaks", pmcid: "PMC1", doi: "10.1234/oak" }],
  );
  assert.equal(all.length, 1);
  assert.equal(all[0].pmcid, "PMC1");
  assert.equal(all[0].title, r.title);
  assert.throws(() => parse("bad data"));
  assert.throws(() => parse("x".repeat(5000000)));
});
test("passages retain page, quote and source", () => {
  const [hit] = passages(["", "A red oak, here."], "RED oak", "tree.pdf");
  assert.deepEqual(hit, {
    source: "tree.pdf",
    page: 2,
    quote: "A red oak, here.",
  });
  assert.deepEqual(passages(["abc"], "", "text"), []);
});
test("PDF reader handles local bytes and destroys task", async () => {
  let closed = false;
  const lib = {
    getDocument(opts) {
      assert.equal(opts.isEvalSupported, false);
      return {
        promise: Promise.resolve({
          numPages: 1,
          getPage: async () => ({
            getTextContent: async () => ({
              items: [{ str: "oak" }, { str: "forest" }],
            }),
          }),
        }),
        destroy() {
          closed = true;
        },
      };
    },
  };
  assert.deepEqual(await extractPDF(lib, new Uint8Array([1])), ["oak forest"]);
  assert.ok(closed);
});
test("no network on invalid operations or unsafe identifiers", async (t) => {
  const m = t.mock.method(globalThis, "fetch", () => {
    throw Error("no");
  });
  for (const args of [
    ["pdf", "PMC1/x"],
    ["doi", "https://example.com"],
    ["PubMed", "a".repeat(501)],
    ["bad", "a"],
    ["pdf", "PMC1\n"],
  ])
    assert.ok((await handle(args[0], [args[1]])).error);
  assert.equal(m.mock.callCount(), 0);
});
test("search transports fixed hosts, mapped metadata, and no redirects", async (t) => {
  const answers = [
    { esearchresult: { idlist: ["12"] } },
    {
      result: {
        12: { title: "Maples", articleids: [{ idtype: "pmc", value: "PMC1" }] },
      },
    },
    {
      resultList: {
        result: [{ title: "Leaves", abstractText: "<p>Green</p>" }],
      },
    },
    { message: { items: [{ title: ["Trees"] }] } },
    { message: { DOI: "10.1234/xy", title: ["A tree"] } },
  ];
  const hosts = [];
  t.mock.method(globalThis, "fetch", async (url, opts) => {
    assert.equal(opts.redirect, "error");
    hosts.push(new URL(url).hostname);
    return Response.json(answers.shift());
  });
  for (const [op, q, field, value] of [
    ["PubMed", "oak", "pmcid", "PMC1"],
    ["Europe PMC", "oak", "abstract", "Green"],
    ["Crossref", "oak", "title", "Trees"],
    ["doi", "10.1234/xy", "title", "A tree"],
  ])
    assert.equal((await handle(op, [q]))[0][field], value);
  assert.deepEqual(hosts, [
    "eutils.ncbi.nlm.nih.gov",
    "eutils.ncbi.nlm.nih.gov",
    "www.ebi.ac.uk",
    "api.crossref.org",
    "api.crossref.org",
  ]);
});
test("OA requires matching metadata and real PDF header; ignores remote URLs", async (t) => {
  const info = {
    pmcid: "PMC1",
    is_pmc_openaccess: true,
    pdf_url: "https://invalid.test",
  };
  const answers = [
    Response.json({ ...info, is_pmc_openaccess: false }),
    Response.json(info),
    new Response("html"),
    Response.json(info),
    new Response("%PDF-1.6"),
  ];
  t.mock.method(globalThis, "fetch", async (url) => {
    assert.match(
      String(url),
      /^https:\/\/pmc-oa-opendata\.s3\.amazonaws\.com\/PMC1\.1\/PMC1\.1\.(json|pdf)$/,
    );
    return answers.shift();
  });
  for (let i = 0; i < 2; i++) assert.ok((await handle("pdf", ["PMC1"])).error);
  assert.equal((await handle("pdf", ["PMC1"])).bytes.length, 8);
});
