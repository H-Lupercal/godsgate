const fs = require("node:fs");
const path = require("node:path");
const { randomUUID } = require("node:crypto");
const { catalog } = require("./core.cjs");

// Exact public landing pages only. Manifests cannot add hosts or URL parameters.
const destinations = [
  "https://powo.science.kew.org/",
  "https://www.inaturalist.org/",
  "https://www.gbif.org/",
  "https://ebird.org/",
  "https://www.biodiversitylibrary.org/",
  "https://www.catalogueoflife.org/",
  "https://www.worldfloraonline.org/",
];
const limit = 65536;
const record = (properties) => ({
  type: "object",
  additionalProperties: false,
  required: Object.keys(properties),
  properties,
});
const array = (items, maxItems, minItems = 0) => ({
  type: "array",
  items,
  minItems,
  maxItems,
});
const text = (maxLength, pattern = "^[^\\p{C}\\p{Zl}\\p{Zp}]+$") => ({
  type: "string",
  minLength: 1,
  maxLength,
  pattern,
});
const schema = {
  $schema: "https://json-schema.org/draft/2020-12/schema",
  title: "Fieldkit community extension v1",
  description:
    "At least one entry. Declare external-links exactly when tools are present. Trim text and use unique tool names. Max 64 KiB.",
  ...record({
    schema: { const: 1 },
    id: text(48, "^[a-z][a-z0-9-]*$"),
    name: text(80),
    version: text(24, "^[0-9]+[.][0-9]+[.][0-9]+$"),
    permissions: array({ const: "external-links" }, 1),
    tools: array(
      record({
        name: text(80),
        use: text(300),
        area: text(80),
        url: { enum: destinations },
      }),
      8,
    ),
    tutorials: array(
      record({ title: text(80), steps: array(text(500), 16, 1) }),
      8,
    ),
    presets: array(
      record({
        title: text(80),
        text: text(4096, "^(?:[^\\p{C}\\p{Zl}\\p{Zp}]|\\n)+$"),
      }),
      8,
    ),
  }),
};
const examples = [
  {
    schema: 1,
    id: "plant-walk",
    name: "Plant walk",
    version: "1.0.0",
    permissions: ["external-links"],
    tools: [
      {
        name: "Plant name reference",
        use: "Check a plant name against the Kew checklist.",
        url: destinations[0],
        area: "Botany",
      },
    ],
    tutorials: [
      {
        title: "Review a field note",
        steps: [
          "Keep the original name in your notes.",
          "Compare the spelling and reported range with a reference.",
          "Record the source and any uncertainty separately.",
        ],
      },
    ],
    presets: [
      {
        title: "Observation note",
        text: "Date:\nHabitat:\nOriginal name:\nReference:\nUncertainty:",
      },
    ],
  },
  {
    schema: 1,
    id: "bird-count",
    name: "Bird count notebook",
    version: "1.0.0",
    permissions: [],
    tools: [],
    tutorials: [
      {
        title: "Compare two counts",
        steps: [
          "Note the observation duration for each visit.",
          "Report counts and duration together. Do not treat missed observations as absences.",
        ],
      },
    ],
    presets: [
      {
        title: "Visit record",
        text: "Date:\nDuration (min):\nSpecies:\nCount:\nConditions:",
      },
    ],
  },
];
class Invalid extends Error {}
function check(ok, message) {
  if (!ok) throw new Invalid(message);
}
// Only interpret the fixed subset above, never a schema supplied by an extension.
function validate(value, rule, key = "Manifest") {
  const message = `Check ${key} against the extension schema.`;
  if (Object.hasOwn(rule, "const")) return check(value === rule.const, message);
  if (rule.enum)
    return check(
      rule.enum.includes(value),
      "Choose an exact HTTPS landing page from the extension schema.",
    );
  if (rule.type === "object") {
    check(
      value &&
        typeof value === "object" &&
        !Array.isArray(value) &&
        Object.keys(value).length === rule.required.length,
      message,
    );
    for (const field of rule.required) {
      check(Object.hasOwn(value, field), `Missing ${field}.`);
      validate(value[field], rule.properties[field], `${key}.${field}`);
    }
  } else if (rule.type === "array") {
    check(
      Array.isArray(value) &&
        value.length >= rule.minItems &&
        value.length <= rule.maxItems,
      message,
    );
    value.forEach((item, i) => validate(item, rule.items, `${key}[${i}]`));
  } else
    check(
      typeof value === "string" &&
        value &&
        value.trim() === value &&
        [...value].length <= rule.maxLength &&
        new RegExp(rule.pattern, "u").test(value),
      message,
    );
}
function verify(pack) {
  validate(pack, schema);
  check(
    pack.tools.length + pack.presets.length + pack.tutorials.length,
    "Include a tool, tutorial or preset.",
  );
  check(
    !!pack.permissions.length === !!pack.tools.length,
    "Declare external-links only and always when there are tools.",
  );
  check(
    Buffer.byteLength(JSON.stringify(pack, null, 2)) <= limit,
    "Formatted extension exceeds 64 KiB.",
  );
}
const fold = (name) => name.normalize("NFKC").toLowerCase();
function checkRegistry(rows) {
  check(
    Array.isArray(rows) && rows.length <= 32,
    "The local extension limit is 32.",
  );
  const names = new Set(catalog.map((tool) => fold(tool.name))),
    ids = new Set();
  for (const row of rows) {
    check(
      row && typeof row.enabled === "boolean" && Object.keys(row).length === 2,
      "Invalid local record.",
    );
    const pack = row.pack;
    verify(pack);
    check(!ids.has(pack.id), "That extension ID is already installed.");
    ids.add(pack.id);
    for (const tool of pack.tools) {
      const name = fold(tool.name);
      check(
        !names.has(name),
        "Tool names must be unique, including disabled and built-in tools.",
      );
      names.add(name);
    }
  }
}
function parse(raw) {
  check(
    typeof raw === "string" && Buffer.byteLength(raw) <= limit,
    "Use a JSON manifest up to 64 KiB.",
  );
  let pack;
  try {
    pack = JSON.parse(raw);
  } catch {
    throw new Invalid("Invalid JSON. Check quotes and commas.");
  }
  checkRegistry([{ pack, enabled: true }]);
  return pack;
}
function load(file) {
  try {
    const stat = fs.lstatSync(file);
    if (!stat.isFile() || stat.size > 33 * limit) throw new Error();
    const rows = JSON.parse(fs.readFileSync(file, "utf8"));
    checkRegistry(rows);
    return rows;
  } catch (e) {
    if (e.code === "ENOENT") return [];
    throw new Invalid(
      "Cannot read local extensions.json safely. Restore a valid backup before editing.",
    );
  }
}
function save(file, rows) {
  checkRegistry(rows);
  const tmp = `${file}.${randomUUID()}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(rows), { mode: 0o600, flag: "wx" });
  try {
    fs.renameSync(tmp, file);
  } catch (e) {
    fs.unlinkSync(tmp);
    throw e;
  }
  return { ok: true };
}
const tools = (rows) =>
  rows.flatMap((row) => (row.enabled ? row.pack.tools : []));
const warning =
  "The site receives your IP and normal browser data. No project files are sent. Accounts and fees are unknown. Check the destination before continuing.";
async function confirm(ctx, message, detail, label) {
  const { response } = await ctx.dialog.showMessageBox(ctx.win, {
    type: "warning",
    message,
    detail,
    buttons: ["Cancel", label],
    defaultId: 0,
    cancelId: 0,
    noLink: true,
  });
  return response === 1;
}
async function handle(op, args, ctx) {
  try {
    check(
      Array.isArray(args) &&
        args.length ===
          (["templates", "installed", "list"].includes(op) ? 0 : 1),
      "Invalid extension request.",
    );
    const [arg] = args;
    if (op === "templates") return { examples, schema };
    if (op === "review") return parse(arg);
    const file = path.join(ctx.dir, "extensions.json");
    const rows = load(file);
    if (op === "installed") return rows;
    if (op === "list") return tools(rows);
    check(
      typeof arg === "string" && (op === "install" || arg.length <= 160),
      "Invalid extension selection.",
    );
    if (op === "open") {
      const tool = tools(rows).find((t) => t.name === arg);
      check(tool, "Select an enabled community tool.");
      if (
        !(await confirm(
          ctx,
          "Open a community link in your browser?",
          `${tool.url}\n\n${warning}`,
          "Open in browser",
        ))
      )
        return { cancelled: true };
      check(
        tools(load(file)).some((t) => t.name === arg && t.url === tool.url),
        "Tool changed or disabled.",
      );
      await ctx.shell.openExternal(tool.url);
      return { ok: true };
    }
    const row = rows.find((item) => item.pack.id === arg);
    if (op !== "install") check(row, "Extension not found.");
    if (op === "export") return JSON.stringify(row.pack, null, 2);
    if (op === "disable") {
      row.enabled = false;
      return save(file, rows);
    }
    check(
      ["install", "enable", "remove"].includes(op),
      "Unsupported extension request.",
    );
    const pack = op === "install" ? parse(arg) : row.pack;
    const label = { install: "Install", enable: "Enable", remove: "Remove" }[
      op
    ];
    const links = [...new Set(pack.tools.map((t) => t.url))];
    const detail = [
      `${pack.id} · ${pack.version}`,
      op === "remove"
        ? "Removes this local extension for all projects. Saved notes remain."
        : `Unverified content for all projects. ${pack.tutorials.length} tutorials, ${pack.presets.length} text presets, ${pack.tools.length} links. No code or project access.`,
      op === "remove"
        ? ""
        : links.length
          ? `External links (confirmation every time):\n${links.join("\n")}\n\n${warning}`
          : "Offline only.",
    ].join("\n\n");
    const before = JSON.stringify(rows);
    if (op === "install") rows.push({ enabled: true, pack });
    if (op === "remove") rows.splice(rows.indexOf(row), 1);
    if (op === "enable") row.enabled = true;
    checkRegistry(rows);

    if (!(await confirm(ctx, `${label} community extension?`, detail, label)))
      return { cancelled: true };
    check(
      JSON.stringify(load(file)) === before,
      "Extensions changed. Refresh and try again.",
    );
    return save(file, rows);
  } catch (e) {
    if (op === "list") return [];
    return {
      error:
        e instanceof Invalid
          ? e.message
          : "Extension operation failed. Check local storage or browser settings.",
    };
  }
}
module.exports = { handle };
