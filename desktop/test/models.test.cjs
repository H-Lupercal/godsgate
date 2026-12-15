const test = require("node:test"),
  assert = require("node:assert/strict"),
  http = require("node:http");
const { createManager } = require("../app/models.cjs");
const name = "qwen2.5:1.5b",
  vision = "gemma3:4b";
const { fit } = require("../app/models.js");
test("RAM fit distinguishes total and current pressure from storage warning", () => {
  const m = { ram: 8, gb: 3.3 };
  assert.match(fit(m, { ram: 4e9, free: 2e9 }), /Below/);
  assert.match(fit(m, { ram: 16e9, free: 1e9 }), /tight/);
  assert.match(fit(m, { ram: 16e9, free: 10e9, disk: 1e9 }), /space/);
  assert.match(fit(m, { ram: 16e9, free: 10e9 }), /Likely/);
});
test("vision checks capabilities and uses the images array only on confirmation", async (t) => {
  const s = await setup(t);
  s.models = [{ name: vision }];
  const png =
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=";
  s.show.capabilities = ["completion"];
  assert.ok((await s.call("run", vision, png)).error);
  s.show.capabilities.push("vision");
  assert.ok((await s.call("run", vision, png)).text);
  assert.deepEqual(s.calls.at(-1)[2].images, [png]);
});
test("a remote alias is not a free slot for downloading over", async (t) => {
  const s = await setup(t);
  s.models = [{ name: vision, remote_host: "remote" }];
  assert.ok((await s.call("pull", vision)).error);
  assert.equal(s.dialogs.length, 0);
});
test("a completed transfer does not imply the tag is still installed after removal", async (t) => {
  const s = await setup(t);
  s.hold = true;
  await s.call("pull", vision);
  await until(() => s.finish);
  s.finish();
  await until(async () => (await s.call("progress")).status === "installed");
  assert.ok((await s.call("delete", vision)).removed);
  assert.deepEqual(await s.call("progress"), {});
});
test("local hardware report exposes display adapter, not assumed accelerator support", async () => {
  const manager = createManager(
    () => 11434,
    async () => ({
      gpuDevice: [{ active: true, deviceString: "Test adapter" }],
    }),
  );
  assert.equal((await manager("info", [], {})).gpu, "Test adapter");
});
async function setup(t) {
  const state = {
    models: [{ name, size: 987 }],
    calls: [],
    approve: true,
    dialogs: [],
    show: { capabilities: ["completion", "vision"] },
  };
  const server = http.createServer(async (req, res) => {
    let text = "";
    for await (const chunk of req) text += chunk;
    const body = text ? JSON.parse(text) : {};
    state.calls.push([req.method, req.url, body]);
    switch (req.url) {
      case "/api/tags":
        if (state.redirect) {
          res.writeHead(302, { Location: "/escaped" });
          return res.end();
        }
        return res.end(JSON.stringify({ models: state.models }));
      case "/api/show":
        return res.end(JSON.stringify(state.show));
      case "/api/generate":
        return res.end(
          JSON.stringify({ response: "Green leaves.", done: true }),
        );
      case "/api/delete":
        if (!state.ignore) state.models = [];
        return res.end("{}");
      case "/api/pull":
        res.write('{"status":"pulling layer","completed":2,"total":10}\n');
        if (state.hold) {
          state.finish = () => {
            state.models.push({ name: body.model });
            res.write('{"stat');
            res.end('us":"success"}');
          };
          return;
        }
        return res.end(state.end || '{"error":"private details"}');
      default:
        res.writeHead(404);
        res.end();
    }
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  t.after(() => {
    server.closeAllConnections();
    server.close();
  });
  const manager = createManager(() => server.address().port);
  state.call = (op, ...args) =>
    manager(op, args, {
      dir: process.cwd(),
      dialog: {
        showMessageBox: async (_, d) => {
          state.dialogs.push(d);
          return { response: state.approve ? 1 : 0 };
        },
      },
    });
  return state;
}
async function until(fn) {
  for (let i = 0; i < 100; i++) {
    const result = await fn();
    if (result) return result;
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
  assert.fail("timed out");
}
test("offline catalog and hardware, local inventory only, no redirect", async (t) => {
  const s = await setup(t);
  const info = await s.call("info");
  assert.ok(info.ram > 0);
  assert.ok(info.catalog.every((m) => m.gb && m.ram && m.license));
  assert.equal(s.calls.length, 0);
  s.models.push({ name: vision, remote_host: "remote" }, { name: "foo:cloud" });
  assert.deepEqual((await s.call("scan")).models, [{ name, size: 987 }]);
  s.redirect = true;
  assert.ok((await s.call("scan")).error);
  assert.ok(s.calls.every((c) => c[1] === "/api/tags"));
});
test("invalid port, unlisted tags, unsupported images, oversize notes rejected before requests", async (t) => {
  const s = await setup(t);
  assert.ok((await createManager(() => 80)("scan", [], {})).error);
  for (const args of [
    ["pull", "bad"],
    ["delete", "../"],
    ["run", name, "x".repeat(5000)],
    ["run", vision, "not png"],
    ["pull", vision, "http://example.org"],
  ])
    assert.ok((await s.call(...args)).error);
  assert.equal(s.calls.length, 0);
});
test("decline model changes and run; no mutation", async (t) => {
  const s = await setup(t);
  s.approve = false;
  for (const args of [
    ["pull", vision],
    ["delete", name],
    ["run", name, "Leaf"],
  ])
    assert.ok((await s.call(...args)).cancelled);
  assert.ok(s.calls.every((c) => c[0] === "GET"));
  assert.ok(s.dialogs.every((d) => d.defaultId === 0 && d.cancelId === 0));
});
test("run installed local model only; remote mapping refused; deletion verified", async (t) => {
  const s = await setup(t);
  assert.ok((await s.call("run", name, "leaf")).text);
  assert.equal(s.calls.at(-1)[2].stream, false);
  s.show.remote_model = "example";
  assert.ok((await s.call("run", name, "leaf")).error);
  assert.equal(s.calls.filter((c) => c[1] === "/api/generate").length, 1);
  s.ignore = true;
  assert.ok((await s.call("delete", name)).error);
  s.ignore = false;
  assert.ok((await s.call("delete", name)).removed);
  assert.ok((await s.call("run", name, "leaf")).error);
});
test("pull tracks per-layer progress across chunks and confirms installation", async (t) => {
  const s = await setup(t);
  s.hold = true;
  assert.equal((await s.call("pull", vision)).status, "downloading");
  await until(async () => (await s.call("progress")).completed === 2);
  assert.ok((await s.call("pull", vision)).error);
  s.finish();
  await until(async () => (await s.call("progress")).status === "installed");
  assert.equal(s.calls.at(-1)[1], "/api/tags");
});
test("pull cancellation, retry and failure do not leak diagnostics or claim success", async (t) => {
  const s = await setup(t);
  s.hold = true;
  await s.call("pull", vision);
  await until(() => s.finish);
  assert.equal((await s.call("cancel", vision)).status, "cancelled");
  s.hold = false;
  await s.call("pull", vision);
  await until(async () => (await s.call("progress")).status === "failed");
  assert.doesNotMatch(JSON.stringify(await s.call("progress")), /private/);
  s.end = '{"status":"success"}';
  await s.call("pull", vision);
  await until(async () => (await s.call("progress")).status === "failed");
});
