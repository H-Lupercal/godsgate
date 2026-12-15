const fs = require("node:fs"),
  path = require("node:path");
const { catalog, actions, validPort } = require("./core.cjs");
const allowed = new Set(catalog.map((t) => t.name));
const tools = [
  {
    name: "search_catalog",
    description: "Search installed catalog metadata. No network calls.",
    inputSchema: {
      type: "object",
      properties: { query: { type: "string" } },
      required: ["query"],
      additionalProperties: false,
    },
  },
  {
    name: "setup_status",
    description:
      "Read dyohelix port and availability of built-in tools. No secrets.",
    inputSchema: {
      type: "object",
      properties: {},
      additionalProperties: false,
    },
  },
  {
    name: "prepare_setup",
    description:
      "Prepare favorites and optional Ollama port and model for review. Replaces the pending plan. User must apply in dyohelix > Agent setup. Never send keys.",
    inputSchema: {
      type: "object",
      properties: {
        favorites: { type: "array", items: { type: "string" }, maxItems: 20 },
        port: { type: "integer", minimum: 1024, maximum: 65535 },
        model: { type: "string", maxLength: 128 },
      },
      required: ["favorites"],
      additionalProperties: false,
    },
  },
];
function validate(plan) {
  if (
    !plan ||
    Object.keys(plan).some(
      (k) => !["favorites", "port", "model"].includes(k),
    ) ||
    !Array.isArray(plan.favorites) ||
    plan.favorites.length > 20 ||
    plan.favorites.some((n) => !allowed.has(n)) ||
    ("port" in plan && !validPort(plan.port)) ||
    ("model" in plan &&
      (!plan.port ||
        typeof plan.model !== "string" ||
        !/^[\w./:-]{1,128}$/.test(plan.model)))
  )
    throw Error("Invalid setup");
  return plan;
}
function write(dir, file, value) {
  const dest = path.join(dir, file),
    temp = dest + "." + process.pid + ".tmp";
  fs.writeFileSync(temp, JSON.stringify(value), { mode: 0o600 });
  fs.renameSync(temp, dest);
}
function read(dir, file, def) {
  const dest = path.join(dir, file);
  return fs.existsSync(dest) ? JSON.parse(fs.readFileSync(dest, "utf8")) : def;
}
function rpc(msg, dir) {
  const { id, method, params } = msg,
    base = { jsonrpc: "2.0", id };
  if (id === undefined) return;
  const ok = (result) => ({ ...base, result }),
    fail = (code, message) => ({ ...base, error: { code, message } });
  if (method === "initialize")
    return ok({
      protocolVersion: [
        "2024-11-05",
        "2025-03-26",
        "2025-06-18",
        "2025-11-25",
      ].includes(params?.protocolVersion)
        ? params.protocolVersion
        : "2025-06-18",
      capabilities: { tools: {} },
      serverInfo: { name: "dyohelix", version: "0.4.1" },
    });
  if (method === "ping") return ok({});
  if (!fs.existsSync(path.join(dir, "enabled")))
    return fail(-32000, "Enable agent setup in dyohelix.");
  if (method === "tools/list") return ok({ tools });
  if (method !== "tools/call") return fail(-32601, "Unknown method");
  const args = params?.arguments;
  const text = (value) =>
    ok({ content: [{ type: "text", text: JSON.stringify(value) }] });
  try {
    switch (params?.name) {
      case "search_catalog":
        if (typeof args.query !== "string") throw Error();
        return text(
          catalog
            .filter((t) =>
              args.query
                .toLowerCase()
                .trim()
                .split(/\s+/)
                .every((q) =>
                  [t.name, t.use, t.area, ...(t.providers || [])]
                    .join(" ")
                    .toLowerCase()
                    .includes(q),
                ),
            )
            .slice(0, 30)
            .map((t) => ({
              name: t.name,
              use: t.use,
              providers: t.providers || [],
              integrated: Object.hasOwn(actions, t.name),
            })),
        );
      case "setup_status":
        return text({
          port: read(dir, "prefs.json", {}).port || 11434,
          tools: Object.keys(actions),
          pending: fs.existsSync(path.join(dir, "pending.json")),
        });
      case "prepare_setup":
        write(dir, "pending.json", validate(args));
        return text("Queued for approval. Select Refresh in Agent setup.");
      default:
        return fail(-32602, "Tool not allowed");
    }
  } catch {
    return fail(
      -32602,
      "Check tool parameters, catalog names and app permissions.",
    );
  }
}
function serve(dir, exit) {
  const rl = require("node:readline").createInterface({
    input: process.stdin,
    crlfDelay: Infinity,
  });
  rl.on("line", (line) => {
    let out;
    try {
      if (line.length > 65536) throw Error();
      out = rpc(JSON.parse(line), dir);
    } catch {
      out = {
        jsonrpc: "2.0",
        id: null,
        error: { code: -32700, message: "Invalid JSON" },
      };
    }
    if (out) process.stdout.write(JSON.stringify(out) + "\n");
  });
  rl.on("close", () => process.stdout.write("", exit));
}
module.exports = { validate, read, write, rpc, serve };
