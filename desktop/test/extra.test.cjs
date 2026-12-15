const { test } = require("node:test"),
  assert = require("node:assert/strict");
const { run } = require("../app/core.cjs");
const { palette } = require("../app/pixels.js");
const { rpc, validate } = require("../app/agent.cjs");
test("palette counts all pixels including uniform inputs", () => {
  assert.deepEqual(palette([12, 10, 2, 255]), [
    { color: "#0c0a02", pixels: 1, percent: 100 },
  ]);
  assert.equal(palette([0, 0, 0, 255, 255, 255, 255, 255]).length, 2);
});
test("reject remote ports, model names with whitespace and agent credentials", () => {
  for (const a of [
    { favorites: [], port: 22 },
    { favorites: [], model: "not a model", port: 11434 },
    { favorites: [], key: "secret" },
    { favorites: [], port: "11434" },
  ])
    assert.throws(() => validate(a));
  assert.equal(rpc({ method: "notifications/initialized" }, "."), undefined);
});
test("keyed lookups do not reflect credentials or request URLs", async () => {
  const result = await run(
    "OpenAlex",
    "test",
    { key: "test-token" },
    async (url, opt) => {
      assert.equal(new URL(url).host, "api.openalex.org");
      assert.equal(opt.redirect, "error");
      return Response.json({ results: [{ title: "Article", url }] });
    },
  );
  assert.ok(!JSON.stringify(result).includes("test-token"));
  await assert.rejects(
    run(
      "GBIF",
      "Dudleya",
      {},
      async () => new Response("not allowed", { status: 429 }),
    ),
    /quota/,
  );
});
test("Pl@ntNet sends image only to fixed provider and returns taxon with score", async () => {
  const result = await run(
    "Pl@ntNet API",
    new Uint8Array([255, 216, 255, 217]),
    { key: "unit-test" },
    async (url, opts) => {
      assert.equal(new URL(url).host, "my-api.plantnet.org");
      assert.equal(opts.body.get("images").name, "plant.jpg");
      return Response.json({
        results: [{ species: { scientificName: "Example" }, score: 0.4 }],
      });
    },
  );
  assert.equal(result[0].name, "Example");
});
