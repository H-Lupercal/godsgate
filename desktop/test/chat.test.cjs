const { test } = require("node:test");
const assert = require("node:assert/strict");
const {
  checkPlan,
  guard,
  environment,
  prompt,
  local,
  command,
  parse,
} = require("../app/chat.cjs");
const plan = (...actions) => checkPlan({ reply: "Ready", actions });
test("reject unknown capabilities, arbitrary URLs, injected fields and unbounded tasks", () => {
  for (const action of [
    ["key", "OpenAlex"],
    ["shell", "ls"],
    ["website", "https://example.org"],
    ["run", "ESM3", "abc"],
    ["visit", "constructor"],
    ["run", "Pl@ntNet API", "file"],
    ["favorite", "GBIF", "other"],
    ["run", "GBIF", "a".repeat(301)],
    ["page", "__proto__"],
    ["run", "GBIF", "x\nfoo"],
  ])
    assert.throws(() => plan(action));
  assert.throws(() => plan(...Array(9).fill(["favorite", "GBIF"])));
  assert.throws(() =>
    checkPlan({ actions: [], reply: "yes", secret: "anything" }),
  );
  assert.equal(
    plan(
      ["favorite", "GBIF"],
      ["run", "GBIF", "Dudleya"],
      ["provider", "Biohub"],
    ).actions.length,
    3,
  );
});
test("no saved secrets, API variables, files or profile data in requests", () => {
  for (const value of [
    "test-only",
    "api_key=whatever",
    "Bearer abc123",
    "sk-proj-" + "x".repeat(17),
    "password: hello",
    "ghp_" + "x".repeat(36),
  ])
    assert.throws(() => guard(value, ["test-only"]));
  const env = environment({
    PATH: "/usr/bin",
    HOME: "/demo",
    OPENAI_API_KEY: "secret",
    CLAUDE_CODE_OAUTH_TOKEN: "secret",
    NODE_OPTIONS: "secret",
    GITHUB_TOKEN: "secret",
  });
  assert.ok(!JSON.stringify(env).includes("secret"));
  assert.throws(() => command("constructor"));
  assert.throws(() => command("sh"));
  const text = prompt("hello", []);
  assert.ok(text.includes("GBIF"));
  assert.ok(!text.includes("vault.json"));
});
test("local actions use canonical names and strict structured replies", () => {
  assert.deepEqual(local("/favorite gbif").actions, [["favorite", "GBIF"]]);
  assert.deepEqual(local("/run GBIF | Dudleya").actions, [
    ["run", "GBIF", "Dudleya"],
  ]);
  assert.throws(() => local("/website https://example.org"));
  assert.equal(parse('```json\n{"reply":"OK","actions":[]}\n```').reply, "OK");
  assert.throws(() => parse("not json"));
  assert.throws(() => parse('{"reply":"OK","actions":[["key","OpenAlex"]]}'));
});
test("only permitted local model ports and valid names can be configured", () => {
  assert.throws(() => plan(["configure", "1023", "other"]));
  assert.throws(() => plan(["configure", "11434", "abc;other"]));
  assert.equal(plan(["configure", "11434", "qwen3.5:4b"]).actions.length, 1);
});
