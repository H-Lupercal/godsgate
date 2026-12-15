const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs"),
  path = require("node:path"),
  os = require("node:os");
const chat = require("../app/chat.cjs");
const { validate } = require("../app/agent.cjs");
const { models } = require("../app/core.cjs");
test("custom loopback port works in core, chat and MCP", async (t) => {
  const server = require("node:http").createServer((req, res) => {
    assert.equal(req.url, "/api/tags");
    res.end(JSON.stringify({ models: [{ name: "local-test" }] }));
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  t.after(() => server.close());
  const port = server.address().port;
  assert.deepEqual(await models(port), ["local-test"]);
  assert.equal(validate({ favorites: [], port }).port, port);
  assert.equal(
    chat.local(`/configure ${port} | local-test`).actions[0][1],
    String(port),
  );
  for (const p of [0, 1023, 65536, -5, 1.5, "12345", "localhost:11434"])
    assert.throws(() => validate({ favorites: [], port: p }));
});
test("custom install with spaces outside PATH, stale selection fails closed", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "Other User "));
  const exe = path.join(
    dir,
    process.platform === "win32" ? "codex.exe" : "codex",
  );
  fs.writeFileSync(exe, "", { mode: 0o700 });
  assert.equal(chat.resolve("codex", exe)?.bin, exe);
  assert.equal(chat.resolve("claude", exe), null);
  assert.equal(chat.resolve("codex", "relative/codex"), null);
  fs.renameSync(exe, exe + ".moved");
  assert.equal(chat.resolve("codex", exe), null);
});
