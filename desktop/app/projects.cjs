const fs = require("node:fs"),
  path = require("node:path"),
  { randomUUID, createHash } = require("node:crypto");
const version = require("../package.json").version;
const max = 32 * 1024 * 1024;
const sha = (b) => createHash("sha256").update(b).digest("hex");
function check(ok) {
  if (!ok) throw Error("Project: invalid file, size, name or checksum.");
}
function name(s) {
  check(
    typeof s === "string" &&
      s.trim() &&
      s.length <= 180 &&
      !/[\\/:*?"<>|\p{Cc}\p{Cf}]/u.test(s) &&
      !/^\.|[. ]$|^(vault|cli-paths|prefs|credentials|auth)\.json$|\.(key|pem|env|exe|bat|cmd|sh|ps1|lnk|app|dll|com|desktop)$/i.test(
        s,
      ),
  );
  return s.trim();
}
function bytes(data) {
  check(typeof data === "string" || data instanceof Uint8Array);
  const b = Buffer.from(data);
  check(b.length <= max);
  return b;
}
function event(p, action, details) {
  check(
    typeof action === "string" &&
      action.length <= 200 &&
      JSON.stringify(details).length <= 32768,
  );
  p.events.push({ time: new Date().toISOString(), version, action, details });
  p.events = p.events.slice(-1000);
}
function workspace(dir) {
  const root = path.join(dir, "workspaces");
  fs.mkdirSync(root, { recursive: true, mode: 0o700 });
  const safe = (id) => {
    check(typeof id === "string" && /^[a-f0-9-]{36}$/.test(id));
    return id;
  };
  const location = (id) => path.join(root, safe(id));
  const meta = (id) => path.join(location(id), "project.json");
  function update(p) {
    const dest = meta(p.id),
      tmp = dest + randomUUID();
    fs.writeFileSync(tmp, JSON.stringify(p), { flag: "wx", mode: 0o600 });
    fs.renameSync(tmp, dest);
    return p;
  }
  function get(id) {
    const p = JSON.parse(fs.readFileSync(meta(id), "utf8"));
    check(p.id === id);
    return p;
  }
  function create(label, fill) {
    const p = { id: randomUUID(), name: name(label), files: [], events: [] };
    fs.mkdirSync(location(p.id), { mode: 0o700 });
    event(p, "Created", {});
    if (fill) fill(p);
    return update(p);
  }
  function list() {
    const rows = fs
      .readdirSync(root)
      .filter((k) => /^[a-f0-9-]{36}$/.test(k) && fs.existsSync(meta(k)))
      .map((id) => ({ id, name: get(id).name }));
    if (!rows.length) {
      const { id, name } = create("My research");
      rows.push({ id, name });
    }
    return rows;
  }
  function append(p, label, data, details = {}) {
    const b = bytes(data);
    check(p.files.length < 2000);
    const f = {
      id: randomUUID(),
      name: name(label),
      size: b.length,
      sha256: sha(b),
      kind: path.extname(label).slice(1).toLowerCase() || "file",
      created: new Date().toISOString(),
    };
    event(p, "Added file", { ...details, output: f.name, sha256: f.sha256 });
    fs.writeFileSync(path.join(location(p.id), f.id), b, {
      mode: 0o600,
      flag: "wx",
    });
    p.files.push(f);
    return f;
  }
  function save(id, ...args) {
    const p = get(id);
    const f = append(p, ...args);
    update(p);
    return f;
  }
  function read(id, fid) {
    const f = get(id).files.find((x) => x.id === safe(fid));
    check(f);
    const file = path.join(location(id), fid);
    check(fs.lstatSync(file).isFile() && fs.statSync(file).size <= max);
    const b = fs.readFileSync(file);
    check(sha(b) === f.sha256);
    return b;
  }
  function bundle(id, ids, history = false) {
    const p = get(id);
    check(Array.isArray(ids));
    const files = p.files.filter((x) => ids.includes(x.id));
    check(files.length && files.reduce((n, f) => n + f.size, 0) <= max);
    const out = {
      format: "dyohelix/1",
      version,
      name: p.name,
      files: files.map((f) => ({
        name: f.name,
        sha256: f.sha256,
        created: f.created,
        data: read(id, f.id).toString("base64"),
      })),
      events: history ? p.events : [],
    };
    const data = JSON.stringify(out);
    check(Buffer.byteLength(data) <= max * 2);
    return data;
  }
  function restore(data) {
    check(typeof data === "string" && Buffer.byteLength(data) <= max * 2);
    const x = JSON.parse(data);
    check(
      ["dyohelix/1", "fieldkit/1"].includes(x.format) &&
        Array.isArray(x.files) &&
        x.files.length > 0 &&
        x.files.length <= 2000 &&
        Array.isArray(x.events) &&
        x.events.length <= 1000,
    );
    let total = 0;
    const entries = x.files.map((f) => {
      name(f.name);
      check(typeof f.data === "string");
      const b = Buffer.from(f.data, "base64");
      total += b.length;
      check(total <= max && sha(b) === f.sha256);
      return [f.name, b];
    });
    return create((x.name.slice(0, 150) + " (restored)").trim(), (p) => {
      for (const [n, b] of entries)
        append(p, n, b, { source: "Verified bundle" });
      for (const e of x.events) event(p, "Imported record", { record: e });
      event(p, "Restored", { files: entries.length });
    });
  }
  function log(id, action, details = {}) {
    const p = get(id);
    event(p, action, details);
    update(p);
  }
  return { get, list, create, save, read, bundle, restore, log };
}
async function handle(op, args, { dir, dialog, win, secrets = [] }) {
  const db = workspace(dir),
    [id, a, b, c] = args;
  async function write(label, data) {
    const choice = await dialog.showSaveDialog(win, {
      defaultPath: name(label),
    });
    if (choice.canceled) return false;
    await fs.promises.writeFile(choice.filePath, data, { mode: 0o600 });
    return true;
  }
  const protect = (data) => {
    for (const secret of secrets)
      if (secret && data.includes(secret))
        throw Error("Project: saved credential detected. Export blocked.");
    return data;
  };
  switch (op) {
    case "list":
      return db.list();
    case "get":
      return db.get(id);
    case "create":
      return db.create(id);
    case "read":
      return db.read(id, a);
    case "log":
      return db.log(id, a, b);
    case "save":
      return db.save(id, a, b, c);
    case "export":
      return write(a, protect(bytes(b)));
    case "bundle": {
      const raw = protect(db.bundle(id, a, b === true));
      for (const item of JSON.parse(raw).files) {
        const bytes = protect(Buffer.from(item.data, "base64"));
        if (
          /\.(txt|csv|tsv|json|xml|md|ris|bib|ini|yaml|yml|toml|log)$/i.test(
            item.name,
          ) &&
          /(?:-----BEGIN .*PRIVATE KEY|(?:api[ _-]?key|password|client[ _-]?secret|access[ _-]?token)["']?\s*[:=]\s*["']?[^\s,]{4,}|\b(?:ghp_|sk-proj-|sk-ant-)[\w-]{10,})/i.test(
            bytes.toString(),
          )
        )
          throw Error("Project: possible credential in file. Export blocked.");
      }
      return write("research.dyohelix", raw);
    }
    case "restore":
    case "choose": {
      const restore = op === "restore";
      const picked = await dialog.showOpenDialog(win, {
        properties: restore ? ["openFile"] : ["openFile", "multiSelections"],
        ...(restore
          ? {
              filters: [
                { name: "dyohelix", extensions: ["dyohelix", "fieldkit"] },
              ],
            }
          : {}),
      });
      if (picked.canceled) return restore ? null : [];
      let total = 0;
      check(picked.filePaths.length <= 300);
      for (const file of picked.filePaths) {
        const st = fs.lstatSync(file);
        total += st.size;
        check(
          st.isFile() && st.size <= (restore ? 2 : 1) * max && total <= max * 8,
        );
        name(path.basename(file));
      }
      if (restore)
        return db.restore(
          await fs.promises.readFile(picked.filePaths[0], "utf8"),
        );
      const files = [];
      for (const file of picked.filePaths)
        files.push(
          db.save(id, path.basename(file), await fs.promises.readFile(file), {
            source: "File picker",
          }),
        );
      return files;
    }
    default:
      throw Error("Project: unknown operation.");
  }
}
module.exports = { workspace, handle };
