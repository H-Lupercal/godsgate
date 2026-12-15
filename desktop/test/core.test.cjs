const { test } = require("node:test"),
  assert = require("node:assert/strict");
const fs = require("node:fs"),
  path = require("node:path"),
  os = require("node:os");
const file = path.resolve(__dirname, "../app/core.cjs");
test("offline catalog, working modes and unique IDs", () => {
  assert.ok(fs.existsSync(file), "catalog module missing");
  const { catalog, actions } = require(file);
  assert.equal(catalog.length, 244);
  assert.equal(new Set(catalog.map((x) => x.name)).size, catalog.length);
  for (const t of catalog) assert.match(t.url, /^https:\/\//);
  for (const n of Object.keys(actions))
    assert.ok(
      catalog.some((t) => t.name === n),
      n,
    );
});
test("reject arbitrary URLs, empty names, redirects and missing credentials", async () => {
  const { run } = require(file);
  for (const args of [
    ["https://example.com", "hello"],
    ["GBIF", " "],
    ["UniProt", "../foo"],
    ["Pl@ntNet API", "photo"],
    ["constructor", "xyz"],
  ])
    await assert.rejects(run(...args));
  let seen;
  await run("GBIF", "Dudleya & Rose", {}, async (u, opt) => {
    seen = new URL(u);
    assert.equal(opt.redirect, "error");
    return Response.json({ canonicalName: "Dudleya" });
  });
  assert.equal(seen.hostname, "api.gbif.org");
  assert.equal(seen.searchParams.get("name"), "Dudleya & Rose");
});
test("image mask learns from foreground and background samples", () => {
  const { mask } = require("../app/pixels.js");
  assert.deepEqual(
    [
      ...mask(
        [20, 200, 20, 255, 255, 250, 250, 255],
        [[10, 200, 20]],
        [[250, 250, 250]],
      ),
    ],
    [1, 0],
  );
  assert.throws(() => mask([], [], []));
});
test("agent is opt-in and can only queue validated setup", () => {
  const { rpc } = require("../app/agent.cjs");
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "fieldkit-"));
  const call = (name, args) =>
    rpc(
      {
        jsonrpc: "2.0",
        id: 1,
        method: "tools/call",
        params: { name, arguments: args },
      },
      dir,
    );
  const setup = { favorites: ["GBIF"], port: 11434 };
  assert.ok(call("prepare_setup", setup).error);
  fs.writeFileSync(path.join(dir, "enabled"), "1");
  assert.ok(call("prepare_setup", { favorites: ["shell"] }).error);
  assert.ok(call("prepare_setup", { ...setup, key: "never" }).error);
  assert.ok(call("exec", {}).error);
  assert.ok(call("prepare_setup", setup).result);
  assert.deepEqual(
    JSON.parse(fs.readFileSync(path.join(dir, "pending.json"))),
    setup,
  );
  assert.ok(!fs.existsSync(path.join(dir, "prefs.json")));
});
