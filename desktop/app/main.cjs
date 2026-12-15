const {
  app,
  BrowserWindow,
  ipcMain,
  shell,
  safeStorage,
  session,
  dialog,
  clipboard,
} = require("electron");
const fs = require("node:fs"),
  path = require("node:path"),
  os = require("node:os");
const {
  catalog,
  actions,
  validPort,
  models,
  keys,
  run,
} = require("./core.cjs");
const { validate, read, write, serve } = require("./agent.cjs");
const smoke = process.argv.includes("--dyohelix-smoke");
if (smoke) app.commandLine.appendSwitch("password-store", "basic");
if (smoke)
  app.setPath(
    "userData",
    fs.mkdtempSync(path.join(os.tmpdir(), "dyohelix-test-")),
  );
const dir = app.getPath("userData");
fs.mkdirSync(dir, { recursive: true });
const pending = path.join(dir, "pending.json"),
  enabled = path.join(dir, "enabled");
const lookup = (name) => catalog.find((t) => t.name === name);
const settings = () =>
  read(dir, "prefs.json", {
    favorites: [],
    port: 11434,
    model: "",
    history: [],
    record: true,
  });
const sessionKeys = new Map();
const locked = () =>
  !smoke &&
  safeStorage.isEncryptionAvailable() &&
  (process.platform !== "linux" ||
    ["gnome_libsecret", "kwallet", "kwallet5", "kwallet6"].includes(
      safeStorage.getSelectedStorageBackend(),
    ));
function getKey(name) {
  if (!keys.includes(name)) return;
  const data = read(dir, "vault.json", {});
  return (
    sessionKeys.get(name) ||
    (data[name] && locked()
      ? safeStorage.decryptString(Buffer.from(data[name], "base64"))
      : undefined)
  );
}
function config() {
  return JSON.stringify(
    {
      mcpServers: {
        dyohelix: {
          command: process.execPath,
          args: [
            ...(app.isPackaged ? [] : [app.getAppPath()]),
            "--dyohelix-mcp",
          ],
        },
      },
    },
    null,
    2,
  );
}
function snapshot() {
  const vault = read(dir, "vault.json", {}),
    secure = locked(),
    on = fs.existsSync(enabled);
  return {
    catalog,
    providers: require("./providers.json"),
    actions,
    keys,
    secure,
    version: app.getVersion(),
    prefs: settings(),
    saved: keys.filter((k) => sessionKeys.has(k) || (secure && vault[k])),
    stored: keys.filter((k) => vault[k]),
    agent: on,
    config: config(),
    plan:
      on && fs.existsSync(pending)
        ? validate(read(dir, "pending.json", null))
        : null,
  };
}
function history(name) {
  const prefs = settings();
  if (prefs.record) {
    prefs.history = [
      { name, time: new Date().toISOString() },
      ...prefs.history,
    ].slice(0, 75);
    write(dir, "prefs.json", prefs);
  }
}
const chat = require("./chat.cjs");
let conversation = [],
  activeRequest,
  backend;
function clearChat() {
  activeRequest?.abort();
  activeRequest = null;
  conversation = [];
}
app.on("before-quit", clearChat);
const cliPaths = () => read(dir, "cli-paths.json", {});
function cliStatus() {
  const paths = cliPaths();
  return ["codex", "claude"].map((id) => {
    const exe = chat.resolve(id, paths[id]);
    return {
      id,
      manual: Object.hasOwn(paths, id),
      available: !!exe,
      path: paths[id] || exe?.prefix[0] || exe?.bin || "",
    };
  });
}
async function handle(win, op, a, b) {
  const prefs = settings();
  switch (op) {
    case "module": {
      if (
        ![
          "projects",
          "papers",
          "apps",
          "models",
          "extensions",
          "flows",
          "charts",
          "discover",
          "viewers",
        ].includes(a) ||
        !Array.isArray(b) ||
        typeof b[0] !== "string"
      )
        throw Error();
      const ctx = { dir, dialog, win, shell };
      if (a === "projects" && ["export", "bundle"].includes(b[0]))
        ctx.secrets = keys.map(getKey).filter(Boolean);
      return require("./" + a + ".cjs").handle(b[0], b.slice(1), ctx);
    }
    case "chatAgents":
      return chat.available(cliPaths());
    case "cliStatus":
      return cliStatus();
    case "selectCli": {
      if (!["codex", "claude"].includes(a) || activeRequest) throw Error();
      const paths = cliPaths();
      if (b === "auto") delete paths[a];
      else if (b === "choose") {
        const filename = a + (process.platform === "win32" ? ".exe" : "");
        const pick = await dialog.showOpenDialog(win, {
          title: "Select trusted " + filename + " executable",
          properties: ["openFile", "showHiddenFiles", "noResolveAliases"],
        });
        if (pick.canceled) return false;
        if (!chat.resolve(a, pick.filePaths[0]))
          throw Error("Select a trusted executable named " + filename);
        paths[a] = pick.filePaths[0];
      } else throw Error();
      write(dir, "cli-paths.json", paths);
      clearChat();
      return true;
    }
    case "clearChat":
      clearChat();
      return;
    case "chat": {
      if (
        activeRequest ||
        typeof b !== "string" ||
        !b.trim() ||
        b.length > 2000
      )
        throw Error();
      const secrets = keys.map(getKey).filter(Boolean);
      const text = chat.guard(b.trim(), secrets);
      if (text.startsWith("/")) return chat.local(text);
      if (!["codex", "claude"].includes(a))
        throw Error("Choose an installed agent or use a /command.");
      if (backend !== a) conversation = [];
      backend = a;
      const request = new AbortController();
      activeRequest = request;
      try {
        chat.guard(JSON.stringify(conversation), secrets);
        const plan = await chat.ask(
          a,
          chat.prompt(text, conversation),
          request.signal,
          cliPaths()[a],
        );
        if (request.signal.aborted) throw Error();
        chat.guard(JSON.stringify(plan), [
          ...secrets,
          ...keys.map(getKey).filter(Boolean),
        ]);
        conversation = [...conversation, { user: text, proposal: plan }].slice(
          -4,
        );
        return plan;
      } finally {
        if (activeRequest === request) activeRequest = null;
      }
    }
    case "state":
      return snapshot();
    case "favorite":
      if (!lookup(a)) throw Error();
      prefs.favorites = prefs.favorites.includes(a)
        ? prefs.favorites.filter((n) => n !== a)
        : [...prefs.favorites, a];
      break;
    case "clear":
      prefs.history = [];
      break;
    case "record":
      prefs.record = !!a;
      break;
    case "external": {
      const url = lookup(a)?.url;
      if (!url || new URL(url).protocol !== "https:") throw Error();
      await shell.openExternal(url);
      history(a);
      return;
    }
    case "account":
      if (a === "OpenAlex")
        return shell.openExternal("https://openalex.org/settings/api");
      if (a === "Pl@ntNet API")
        return shell.openExternal("https://my.plantnet.org/");
      throw Error();
    case "key": {
      if (
        !keys.includes(a) ||
        typeof b !== "string" ||
        b.length > 1024 ||
        /\s/.test(b)
      )
        throw Error();
      const data = read(dir, "vault.json", {});
      sessionKeys.delete(a);
      if (!b) delete data[a];
      else if (!locked()) {
        sessionKeys.set(a, b);
        return;
      } else data[a] = safeStorage.encryptString(b).toString("base64");
      write(dir, "vault.json", data);
      return;
    }
    case "models":
      return models(a);
    case "configure":
      if (!validPort(a) || typeof b !== "string" || b.length > 180)
        throw Error();
      prefs.port = a;
      prefs.model = b;
      break;
    case "enable":
      if (a === true) write(dir, "enabled", 1);
      else {
        if (fs.existsSync(enabled)) fs.unlinkSync(enabled);
        if (fs.existsSync(pending)) fs.unlinkSync(pending);
      }
      return;
    case "copy":
      clipboard.writeText(config());
      return;
    case "review": {
      if (!fs.existsSync(enabled) || !fs.existsSync(pending)) throw Error();
      const plan = validate(read(dir, "pending.json", null));
      if (JSON.stringify(a) !== JSON.stringify(plan))
        throw Error("Plan changed. Refresh first.");
      if (b === true) {
        prefs.favorites = [...new Set([...prefs.favorites, ...plan.favorites])];
        if (plan.port) {
          prefs.port = plan.port;
          prefs.model = plan.model || "";
        }
        write(dir, "prefs.json", prefs);
      }
      fs.unlinkSync(pending);
      return;
    }
    case "run": {
      const result = await run(a, b, {
        key: getKey(a),
        port: prefs.port,
        model: prefs.model,
      });
      history(a);
      return result;
    }
    case "offline":
      if (!Object.hasOwn(actions, a) || actions[a][0] !== "Offline")
        throw Error();
      history(a);
      return;
    case "export": {
      if (typeof a !== "string" || a.length > 3000000) throw Error();
      const data = JSON.stringify(JSON.parse(a), null, 2);
      const save = await dialog.showSaveDialog(win, {
        defaultPath: "dyohelix-result.json",
        filters: [{ name: "JSON", extensions: ["json"] }],
      });
      if (!save.canceled && save.filePath) {
        await fs.promises.writeFile(save.filePath, data, { mode: 0o600 });
        return true;
      }
      return false;
    }
    default:
      throw Error();
  }
  write(dir, "prefs.json", prefs);
}
async function launch() {
  session.defaultSession.setPermissionRequestHandler((wc, perm, cb) =>
    cb(false),
  );
  session.defaultSession.setPermissionCheckHandler(() => false);
  const win = new BrowserWindow({
    width: 1280,
    height: 840,
    minWidth: 860,
    minHeight: 620,
    backgroundColor: "#f7f5ee",
    autoHideMenuBar: true,
    icon: path.join(__dirname, "icon.png"),
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      sandbox: true,
      contextIsolation: true,
      nodeIntegration: false,
      devTools: !app.isPackaged,
    },
  });
  win.webContents.on("will-navigate", (e) => e.preventDefault());
  win.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  ipcMain.handle("dyohelix", async (e, op, ...args) => {
    if (
      e.senderFrame !== win.webContents.mainFrame ||
      e.sender !== win.webContents
    )
      return { error: "Invalid frame" };
    try {
      return { value: await handle(win, op, ...args) };
    } catch (err) {
      const msg =
        /^(Project:|Select a trusted executable|Possible secret|Claude Code needs sign-in|Choose an installed agent|Provider returned HTTP|Enter 1 to 300|Check accession|Check PDB ID|Check DOI|Add a key|Plan changed|Choose a downloaded|Result too large)/.test(
          err.message,
        )
          ? err.message
          : op === "chat"
            ? typeof args[1] === "string" && args[1].startsWith("/")
              ? "Invalid command. Check the tool name and syntax."
              : "No valid response. Check CLI version, login and connection, then retry."
            : op === "models"
              ? "No Ollama service found. Check the port and start Ollama."
              : op === "run"
                ? "Request failed. Check the input, connection and provider, then retry."
                : "Could not complete the action. Refresh and check permissions.";
      return { error: msg };
    }
  });
  await win.loadFile(path.join(__dirname, "index.html"));
  if (smoke) {
    try {
      if (!app.isPackaged && process.env.DYOHELIX_CAPTURE) {
        await new Promise((r) => setTimeout(r, 500));
        fs.writeFileSync(
          path.join(os.tmpdir(), "dyohelix-smoke.png"),
          (await win.webContents.capturePage()).toPNG(),
        );
      }
      await require("./smoke.cjs")(win);
      console.log("dyohelix smoke passed");
      app.exit(0);
    } catch (e) {
      console.error(e.message);
      app.exit(1);
    }
  }
}
if (process.argv.includes("--dyohelix-mcp")) {
  app.whenReady().then(() => serve(dir, () => app.exit(0)));
} else if (!smoke && !app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    const win = BrowserWindow.getAllWindows()[0];
    if (win) {
      win.restore();
      win.show();
    }
  });
  app.on("window-all-closed", () => app.quit());
  app
    .whenReady()
    .then(launch)
    .catch(() => app.exit(1));
}
