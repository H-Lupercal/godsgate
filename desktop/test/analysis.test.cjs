const { test } = require("node:test"),
  assert = require("node:assert/strict");
const { profile, figure } = require("../app/analysis.js");
const chat = require("../app/chat.cjs");
test("local descriptive stats exclude missing and non-numeric data", () => {
  const r = profile([
    { count: "3", site: "X" },
    { count: "", site: "Y" },
    { count: "1", site: "Z" },
  ]);
  assert.equal(r[0].mean, 2);
  assert.equal(r[0].missing, 1);
  assert.equal(r[1].mean, null);
  assert.match(
    figure([
      { x: 1, "y<": 2 },
      { x: 2, "y<": 5 },
    ]),
    /y&lt;/,
  );
});
test("allow scoped analysis only, not any file or path", () => {
  assert.deepEqual(chat.local("/analyze summary").actions, [
    ["analyze", "summary"],
  ]);
  assert.throws(() => chat.local("/analyze ../path"));
  assert.throws(() => chat.local("/save /tmp"));
});
test("workflow action rejects non-declarative or invalid nodes before approval", () => {
  const g = {
    version: 1,
    name: "Sites",
    nodes: [
      { id: "in", type: "table" },
      { id: "out", type: "count", column: "plot", from: "in" },
    ],
  };
  assert.equal(chat.local("/workflow " + JSON.stringify(g)).actions.length, 1);
  g.nodes[1].type = "shell";
  assert.throws(() => chat.local("/workflow " + JSON.stringify(g)));
});
