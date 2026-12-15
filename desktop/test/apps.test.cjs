const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const os = require("node:os");
const { createHash } = require("node:crypto");
const { zipSync } = require("fflate");
const {
  createHandler,
  handle,
  readJar,
  launchEnv,
} = require("../app/apps.cjs");
const archive = (label) =>
  Buffer.from(
    zipSync({
      "ImageJ/ij.jar": Buffer.from("PK\x03\x04" + label),
      "ImageJ/plugins/ignore.class": Buffer.from("not installed"),
    }),
  );
const pin = (data, version) => ({
  version,
  sha256: createHash("sha256").update(data).digest("hex"),
  url: "https://example.invalid/fixture.zip",
});
async function setup(t) {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), "fk-apps-"));
  t.after(() => fs.rm(dir, { recursive: true, force: true }));
  const current = archive("new"),
    previous = archive("old");
  const events = [];
  const state = { response: 1, data: current, exe: "/test/java" };
  const ctx = {
    dir,
    dialog: {
      async showMessageBox(win, options) {
        events.push(options.message);
        assert.equal(options.defaultId, 0);
        return { response: state.response };
      },
    },
  };
  const make = (pins) =>
    createHandler({
      pins,
      locate: async (id) => (id === "java" ? state.exe : null),
      request: async (url, opts) => {
        events.push("network");
        assert.equal(opts.redirect, "error");
        return new Response(state.data, state.options);
      },
      start: async (exe, args, cwd, cleanup) => {
        events.push("spawn");
        assert.equal(exe, state.exe);
        assert.deepEqual(await fs.readdir(cwd), ["ij.jar"]);
        assert.equal(
          await fs.readFile(path.join(cwd, "ij.jar"), "latin1"),
          "PK\x03\x04new",
        );
        assert.equal(args[0], "-jar");
        await cleanup();
      },
    });
  const old = pin(previous, "1"),
    latest = pin(current, "2");
  const run = make([latest, old]);
  return {
    dir,
    ctx,
    state,
    current,
    previous,
    events,
    oldRun: make([old]),
    call: (op, ...args) => run(op, args, ctx),
  };
}
test("offline scan and malformed requests never prompt or write", async (t) => {
  const { call, dir, events } = await setup(t);
  assert.equal((await call("list")).managed.status, "absent");
  for (const args of [
    ["launch", "java"],
    ["install", "../../x"],
    ["remove", "qgis"],
    ["install", "imagej", "url"],
    ["shell", "imagej"],
    ["launch", "constructor"],
    ["list", 1],
  ])
    assert.ok((await call(...args)).error);
  assert.deepEqual(events, []);
  assert.deepEqual(await fs.readdir(dir), []);
  assert.ok((await handle("install", ["unknown"], { dir })).error);
});
test("native cancel stops download and all changes", async (t) => {
  const { call, state, dir, events } = await setup(t);
  state.response = 0;
  assert.ok((await call("install", "imagej")).cancelled);
  assert.equal(events.length, 1);
  assert.deepEqual(await fs.readdir(dir), []);
});
test("verified install, launch only the embedded jar, detect tampering, repair and remove", async (t) => {
  const { call, dir, state, events } = await setup(t);
  assert.ok((await call("install", "imagej")).ok);
  assert.equal((await call("list")).managed.status, "current");
  assert.ok((await call("launch", "imagej")).ok);
  assert.ok(events.includes("spawn"));
  assert.deepEqual(await fs.readdir(path.join(dir, "portable-imagej")), [
    "imagej.zip",
  ]);
  const file = path.join(dir, "portable-imagej", "imagej.zip");
  await fs.writeFile(file, "damaged");
  assert.equal((await call("list")).managed.status, "damaged");
  assert.ok((await call("launch", "imagej")).error);
  assert.ok((await call("repair", "imagej")).ok);
  state.response = 0;
  assert.ok((await call("remove", "imagej")).cancelled);
  state.response = 1;
  assert.ok((await call("remove", "imagej")).ok);
  assert.equal((await call("list")).managed.status, "absent");
});
test("updates compare trusted releases and failed verification retains original", async (t) => {
  const { call, state, oldRun, previous, ctx, current } = await setup(t);
  state.data = previous;
  assert.ok((await oldRun("install", ["imagej"], ctx)).ok);
  assert.equal((await call("list")).managed.status, "update");
  assert.ok((await call("update", "imagej")).error);
  assert.equal((await call("list")).managed.version, "1");
  state.data = current;
  assert.ok((await call("update", "imagej")).ok);
  assert.equal((await call("list")).managed.version, "2");
});
test("reject linked storage and missing or oversized jar; do not inherit JVM options or secrets", async (t) => {
  const { call, dir, events } = await setup(t);
  await fs.symlink(dir, path.join(dir, "portable-imagej"), "junction");
  assert.ok((await call("install", "imagej")).error);
  assert.deepEqual(events, []);
  assert.throws(() => readJar(zipSync({ "../ij.jar": Buffer.from("bad") })));
  assert.throws(() =>
    readJar(zipSync({ "ImageJ/ij.jar": new Uint8Array(9 * 1024 * 1024) })),
  );
  const env = launchEnv({
    DISPLAY: ":0",
    JAVA_TOOL_OPTIONS: "bad",
    API_KEY: "secret",
    PATH: "bad",
  });
  assert.equal(env.DISPLAY, ":0");
  assert.equal(env.API_KEY, undefined);
  assert.equal(env.JAVA_TOOL_OPTIONS, undefined);
  assert.notEqual(env.PATH, "bad");
});
test("system launch requires a matching path after confirmation, with no project args", async (t) => {
  const { ctx, state } = await setup(t);
  const calls = [];
  let executable = "/system/inkscape";
  const run = createHandler({
    pins: [pin(Buffer.alloc(0), "1")],
    locate: async (id) => (id === "inkscape" ? executable : null),
    start: async (...args) => calls.push(args),
  });
  assert.equal(
    (await run("list", [], ctx)).apps.find((a) => a.id === "inkscape")
      .executable,
    executable,
  );
  state.response = 0;
  assert.ok((await run("launch", ["inkscape"], ctx)).cancelled);
  state.response = 1;
  assert.ok((await run("launch", ["inkscape"], ctx)).ok);
  ctx.dialog.showMessageBox = async () => {
    executable = null;
    return { response: 1 };
  };
  assert.ok((await run("launch", ["inkscape"], ctx)).error);
  assert.deepEqual(calls, [
    ["/system/inkscape", [], path.dirname("/system/inkscape")],
  ]);
});
test("offline check, no Java, network bounds and serialized prompts", async (t) => {
  const { state, call, dir, ctx } = await setup(t);
  state.options = { headers: { "Content-Length": String(17 * 1024 * 1024) } };
  assert.ok((await call("install", "imagej")).error);
  state.options = { status: 302 };
  assert.ok((await call("install", "imagej")).error);
  state.options = undefined;
  state.data = Buffer.alloc(17 * 1024 * 1024);
  assert.ok((await call("install", "imagej")).error);
  assert.deepEqual(await fs.readdir(dir), []);
  state.exe = null;
  assert.equal((await call("list")).managed.java, null);
  const scan = call("list");
  assert.ok((await call("install", "imagej")).error);
  await scan;
  const prod = await handle("list", [], ctx);
  assert.equal(prod.managed.source, "wsr.imagej.net");
  assert.match(prod.managed.sha256, /^[a-f0-9]{64}$/);
});
test("renderer offers only appropriate actions and requests one install then rescan", async (t) => {
  const { call, events } = await setup(t);
  class Node {
    constructor(tag) {
      this.tag = tag;
      this.children = [];
      this.isConnected = true;
    }
    append(child) {
      this.children.push(child);
    }
    replaceChildren() {
      this.children = [];
    }
    setAttribute(key, val) {
      this[key] = val;
    }
    addEventListener(key, fn) {
      this[key] = fn;
    }
    querySelectorAll(tag) {
      return this.children.flatMap((child) => [
        ...(child.tag === tag ? [child] : []),
        ...child.querySelectorAll(tag),
      ]);
    }
  }
  const root = new Node("div");
  const window = {};
  const source = await fs.readFile(
    path.join(__dirname, "../app/apps.js"),
    "utf8",
  );
  require("node:vm").runInNewContext(source, {
    window,
    document: { createElement: (tag) => new Node(tag) },
  });
  const actions = () => root.querySelectorAll("button");
  const calls = [];
  await window.FieldkitPages.apps(root, {
    call: (...args) => {
      calls.push(args);
      return call(...args);
    },
  });
  assert.deepEqual(events, []);
  assert.deepEqual(
    actions().map((a) => a.textContent),
    ["Rescan & check updates", "Install ImageJ"],
  );
  await actions()[1].click();
  assert.deepEqual(calls, [["list"], ["install", "imagej"], ["list"]]);
  assert.deepEqual(
    actions().map((a) => a.textContent),
    ["Rescan & check updates", "Launch ImageJ", "Remove copy"],
  );
});
