const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const { handle } = require("../app/extensions.cjs");

function setup(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "fk-ext-"));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const prompts = [],
    opened = [];
  const ctx = {
    dir,
    win: {},
    dialog: {
      async showMessageBox(win, options) {
        assert.equal(win, ctx.win);
        prompts.push(options);
        return { response: ctx.response };
      },
    },
    shell: {
      async openExternal(url) {
        opened.push(url);
      },
    },
    response: 1,
  };
  return {
    dir,
    ctx,
    prompts,
    opened,
    call: (op, ...args) => handle(op, args, ctx),
  };
}
const tool = {
  name: "Plant checklist",
  use: "Check accepted names",
  url: "https://powo.science.kew.org/",
  area: "Botany",
};
const pack = {
  schema: 1,
  id: "plant-notes",
  name: "Plant notes",
  version: "1.0.0",
  permissions: ["external-links"],
  tools: [tool],
  tutorials: [{ title: "Field guide", steps: ["Review observations."] }],
  presets: [{ title: "Notes", text: "Date:\nName:" }],
};
const raw = JSON.stringify(pack);

test("local review, cancellation, install, export, disable, re-enable and remove", async (t) => {
  const { call, ctx, prompts } = setup(t);
  assert.deepEqual(await call("review", raw), pack);
  assert.deepEqual(await call("list"), []);
  ctx.response = 0;
  assert.equal((await call("install", raw)).cancelled, true);
  assert.deepEqual(await call("installed"), []);
  assert.ok(prompts[0].detail.includes(tool.url));
  assert.equal(prompts[0].defaultId, 0);
  ctx.response = 1;
  await call("install", raw);
  assert.deepEqual(await call("list"), [tool]);
  assert.deepEqual(JSON.parse(await call("export", pack.id)), pack);
  await call("disable", pack.id);
  assert.deepEqual(await call("list"), []);
  assert.ok((await call("open", tool.name)).error);
  ctx.response = 0;
  await call("enable", pack.id);
  assert.deepEqual(await call("list"), []);
  ctx.response = 1;
  await call("enable", pack.id);
  assert.deepEqual(await call("list"), [tool]);
  await call("remove", pack.id);
  assert.deepEqual(await call("installed"), []);
});

test("only opens an enabled named destination after each approval", async (t) => {
  const { call, ctx, prompts, opened } = setup(t);
  await call("install", raw);
  assert.ok((await call("open", tool.url)).error);
  ctx.response = 0;
  await call("open", tool.name);
  assert.deepEqual(opened, []);
  ctx.response = 1;
  await call("open", tool.name);
  assert.deepEqual(opened, [tool.url]);
  assert.equal(prompts.length, 3);
  assert.ok(prompts[2].detail.includes(tool.url));
  assert.equal(prompts[2].cancelId, 0);
});

test("rejects non-declarative, malformed, oversized and ambiguous packages before consent", async (t) => {
  const { call, prompts } = setup(t);
  for (const change of [
    { schema: 2 },
    { id: "../test" },
    { run: "code" },
    { permissions: [] },
    { permissions: ["external-links", "network"] },
    { name: "x\u202ey" },
    { tools: [tool, tool] },
    { tools: [{ ...tool, name: "gbif" }] },
    { tools: [{ ...tool, script: "x" }] },
    { presets: [{ title: "bad", text: "a".repeat(9000) }] },
    { tutorials: [{ title: "bad", steps: [] }] },
    ...[
      "javascript:void(0)",
      "file:///etc",
      "https://localhost/",
      tool.url + "?key=abc",
      "https://powo.science.kew.org@evil.com/",
      "https://unknown.example/",
    ].map((url) => ({ tools: [{ ...tool, url }] })),
  ]) {
    assert.ok(
      (await call("install", JSON.stringify({ ...pack, ...change }))).error,
      JSON.stringify(change),
    );
  }
  for (const value of [
    "not json",
    null,
    {},
    " ".repeat(65537) + raw,
    raw.replace("{", '{"__proto__":{},'),
  ])
    assert.ok((await call("install", value)).error);
  assert.equal(prompts.length, 0);
});

test("examples round trip; duplicate IDs and names cannot replace an installed tool", async (t) => {
  const { call } = setup(t);
  const { examples, schema } = await call("templates");
  assert.ok(examples.length >= 2);
  assert.equal(schema.additionalProperties, false);
  for (const example of examples)
    assert.deepEqual(await call("review", JSON.stringify(example)), example);
  await call("install", raw);
  assert.ok((await call("install", raw)).error);
  assert.ok(
    (await call("install", JSON.stringify({ ...pack, id: "other" }))).error,
  );
  assert.deepEqual(await call("list"), [tool]);
});

test("an open or install approval cannot override a concurrent disable", async (t) => {
  const { ctx, call, opened } = setup(t);
  await call("install", raw);
  ctx.dialog.showMessageBox = async () => {
    await call("disable", pack.id);
    return { response: 1 };
  };
  assert.ok((await call("open", tool.name)).error);
  assert.deepEqual(opened, []);
  ctx.dialog.showMessageBox = async () => ({ response: 1 });
  await call("enable", pack.id);
  ctx.dialog.showMessageBox = async () => {
    await call("disable", pack.id);
    return { response: 1 };
  };
  const offline = (await call("templates")).examples.find(
    (example) => !example.tools.length,
  );
  assert.ok((await call("install", JSON.stringify(offline))).error);
  assert.deepEqual(await call("installed"), [{ pack, enabled: false }]);
});

test("offline content and markup are inert text; no implicit link permission", async (t) => {
  const { call, prompts, opened } = setup(t);
  const offline = {
    ...pack,
    tools: [],
    permissions: [],
    presets: [{ title: "Text", text: "<b>Observation</b>" }],
  };
  assert.ok(
    (
      await call(
        "install",
        JSON.stringify({ ...offline, permissions: ["external-links"] }),
      )
    ).error,
  );
  assert.ok((await call("install", JSON.stringify(offline))).ok);
  assert.match(prompts[0].detail, /Offline only/);
  assert.deepEqual(await call("list"), []);
  assert.deepEqual(JSON.parse(await call("export", pack.id)), offline);
  assert.deepEqual(opened, []);
});

test("invalid stored permissions never reach discovery or shell", async (t) => {
  const { dir, call, opened } = setup(t);
  await call("install", raw);
  const file = path.join(dir, "extensions.json");
  fs.writeFileSync(
    file,
    fs.readFileSync(file, "utf8").replace(tool.url, "file:///unsafe"),
  );
  assert.deepEqual(await call("list"), []);
  assert.ok((await call("open", tool.name)).error);
  assert.deepEqual(opened, []);
});
