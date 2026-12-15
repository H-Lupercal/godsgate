const { test } = require("node:test");
const assert = require("node:assert/strict");
const { catalog, actions } = require("../app/core.cjs");
test("Biohub resources are searchable external references, never run actions", () => {
  for (const name of [
    "ESM3",
    "ESM Cambrian (ESMC)",
    "ESMFold2",
    "Cytoland",
    "VariantFormer",
    "Virtual Cell Models",
    "AI Workspace",
    "Biohub Benchmarks",
    "CELLxGENE Census",
    "CryoET Data Portal",
    "Tabula Sapiens",
    "OpenCell",
    "ZebraHub",
    "SubCell",
    "VisCy",
    "WaveOrder",
    "CELLxGENE Discover",
  ]) {
    const item = catalog.find((t) => t.name === name);
    assert.ok(item?.providers?.includes("Biohub"), name);
    assert.ok(!Object.hasOwn(actions, name));
    assert.equal(item.access, "Open site");
  }
});
test("all provider pages have guidance, a reference and valid members", () => {
  const providers = require("../app/providers.json");
  assert.deepEqual(Object.keys(providers).sort(), [
    "Allen Institute",
    "Arc Institute",
    "Biohub",
    "Broad Institute",
    "EMBL-EBI",
    "Google DeepMind",
    "Hugging Face",
    "NCBI",
    "NVIDIA BioNeMo",
  ]);
  for (const [name, info] of Object.entries(providers)) {
    const group = catalog.filter((t) => t.providers?.includes(name));
    assert.ok(group.length >= 2, name);
    assert.ok(
      group.some((t) => t.name === info.reference),
      name,
    );
    assert.ok(info.account && info.summary);
  }
  for (const t of catalog)
    for (const p of t.providers || []) assert.ok(Object.hasOwn(providers, p));
});
test("MCP searches provider and tool words without enabling execution", () => {
  const fs = require("node:fs"),
    path = require("node:path"),
    os = require("node:os");
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "fieldkit-provider-"));
  fs.writeFileSync(path.join(dir, "enabled"), "1");
  const { rpc } = require("../app/agent.cjs");
  const result = rpc(
    {
      id: 1,
      method: "tools/call",
      params: { name: "search_catalog", arguments: { query: "biohub census" } },
    },
    dir,
  );
  const hits = JSON.parse(result.result.content[0].text);
  assert.deepEqual(
    hits.map((t) => t.name),
    ["CELLxGENE Census"],
  );
  assert.deepEqual(hits[0].providers, ["Biohub"]);
  assert.equal(hits[0].integrated, false);
});
