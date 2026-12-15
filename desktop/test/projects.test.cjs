const { test } = require("node:test"),
  assert = require("node:assert/strict"),
  fs = require("node:fs"),
  os = require("node:os"),
  path = require("node:path");
const { workspace } = require("../app/projects.cjs");
test("projects stay isolated across restarts, restore verified bundles without trusting filenames", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "projects-"));
  const db = workspace(dir);
  const first = db.list()[0],
    f = db.save(first.id, "field.csv", "a,b\n1,2", { source: "field" });
  assert.equal(workspace(dir).get(first.id).files[0].sha256, f.sha256);
  const other = db.create("Other");
  assert.throws(() => db.read(other.id, f.id));
  assert.throws(() => db.get("../"));
  assert.throws(() => db.save(first.id, "../unsafe", "bad"));
  assert.throws(() => db.save(first.id, "vault.json", "bad"));
  const archive = db.bundle(first.id, [f.id]);
  assert.equal(JSON.parse(archive).format, "dyohelix/1");
  const previous = workspace(
    fs.mkdtempSync(path.join(os.tmpdir(), "upgrade-")),
  );
  const migrated = previous.restore(
    archive.replace("dyohelix/1", "fieldkit/1"),
  );
  assert.equal(migrated.files[0].sha256, f.sha256);
  assert.ok(!archive.includes(dir));
  const copy = db.restore(archive);
  assert.notEqual(copy.id, first.id);
  assert.equal(db.read(copy.id, copy.files[0].id).toString(), "a,b\n1,2");
  assert.equal(copy.files[0].sha256, f.sha256);
  const data = JSON.parse(archive);
  data.files[0].data = "YmFk";
  assert.throws(() => db.restore(JSON.stringify(data)));
  assert.equal(db.list().length, 3);
});
test("exclude saved credentials, sensitive text and unselected data from bundles", async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "isolated-")),
    db = workspace(dir),
    id = db.list()[0].id;
  const a = db.save(id, "private.txt", "password=example123"),
    b = db.save(id, "selected.txt", "oak"),
    c = db.save(id, "notes.txt", "example-credential");
  const { handle } = require("../app/projects.cjs");
  for (const f of [a, c])
    await assert.rejects(
      handle("bundle", [id, [f.id]], { dir, secrets: ["example-credential"] }),
      /credential/,
    );
  assert.equal(JSON.parse(db.bundle(id, [b.id])).files.length, 1);
  assert.deepEqual(JSON.parse(db.bundle(id, [b.id])).events, []);
});
