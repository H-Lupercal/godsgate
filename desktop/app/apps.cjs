const fs = require("node:fs/promises");
const path = require("node:path");
const { spawn } = require("node:child_process");
const { createHash, randomUUID } = require("node:crypto");
const { unzipSync } = require("./vendor/fflate.cjs");

// Newest reviewed release first; retain older digests to recognize upgrades.
// Compare imagej.net/ij/download/zips and wsr.imagej.net/distros/cross-platform before updating the pin.
const releases = [
  {
    version: "1.54",
    url: "https://wsr.imagej.net/distros/cross-platform/ij154.zip",
    sha256: "f13e6d39ae0ac1e2635347e47d597df43716f68608221b819226559b8efa2450",
  },
  {
    version: "1.53",
    sha256: "1ebcc34bd3568f2799bed1832f3ddb4d8e962f02bf002ef18b29d00813482155",
  },
  // Recognize only; never download or launch. Nixpkgs 21.05 applications/graphics/imagej.
  {
    version: "1.50",
    sha256: "97aba6fc5eb908f5160243aebcdc4965726693cb1353d9c0d71b8f5dd832cb7b",
  },
];
const maxBytes = 16 * 1024 * 1024;
const local = [
  {
    id: "qgis",
    name: "QGIS",
    use: "Map field observations",
    linux: "/usr/bin/qgis",
    darwin: "/Applications/QGIS.app/Contents/MacOS/QGIS",
  },
  {
    id: "inkscape",
    name: "Inkscape",
    use: "Edit vector figures",
    linux: "/usr/bin/inkscape",
    darwin: "/Applications/Inkscape.app/Contents/MacOS/inkscape",
    win32: "C:\\Program Files\\Inkscape\\bin\\inkscape.exe",
  },
  {
    id: "rstudio",
    name: "RStudio",
    use: "Explore tables and plots",
    linux: "/usr/lib/rstudio/rstudio",
    darwin: "/Applications/RStudio.app/Contents/MacOS/RStudio",
    win32: "C:\\Program Files\\RStudio\\rstudio.exe",
  },
  {
    id: "system-imagej",
    name: "ImageJ",
    use: "Inspect microscopy images",
    linux: "/usr/bin/imagej",
    darwin:
      "/Applications/ImageJ/ImageJ.app/Contents/MacOS/JavaApplicationStub",
    win32: "C:\\Program Files\\ImageJ\\ImageJ.exe",
  },
];

async function javaPaths() {
  if (process.platform === "linux") return ["/usr/bin/java"];
  const mac = process.platform === "darwin";
  if (!mac && process.platform !== "win32") return [];
  const roots = mac
    ? ["/Library/Java/JavaVirtualMachines"]
    : ["C:\\Program Files\\Java", "C:\\Program Files\\Eclipse Adoptium"];
  const result = [];
  for (const root of roots) {
    const folder = await fs.opendir(root).catch(() => null);
    if (!folder) continue;
    let count = 0;
    for await (const entry of folder) {
      if (++count > 64) break;
      if (
        entry.isDirectory() &&
        /^(?:openjdk|jdk|jre|temurin|zulu)[a-z0-9._+-]*$/i.test(entry.name)
      )
        result.push(
          path.join(
            root,
            entry.name,
            mac ? "Contents/Home/bin/java" : "bin/javaw.exe",
          ),
        );
    }
  }
  return result.sort((a, b) => b.localeCompare(a, "en", { numeric: true }));
}

// No PATH search, shell, registry commands, version probes or arbitrary file picker.
async function locate(id) {
  const paths =
    id === "java"
      ? await javaPaths()
      : [local.find((a) => a.id === id)?.[process.platform]];
  for (const candidate of paths) {
    if (!candidate) continue;
    try {
      const file = await fs.realpath(candidate);
      if (
        file !== candidate &&
        !(
          id === "java" &&
          process.platform === "linux" &&
          /^\/usr\/lib\/jvm\/[\w.+-]+\/(?:jre\/)?bin\/java$/.test(file)
        )
      )
        continue;
      if (!(await fs.lstat(file)).isFile()) continue;
      if (process.platform !== "win32") {
        for (let p = file; p !== path.dirname(p); p = path.dirname(p)) {
          const s = await fs.lstat(p);
          // macOS allows the admin group to maintain /Applications.
          const adminDir =
            process.platform === "darwin" && s.isDirectory() && s.gid === 80;
          if (
            s.uid !== 0 ||
            s.mode & (adminDir ? 0o6002 : 0o6022) ||
            s.isSymbolicLink()
          )
            throw new Error("Not system managed");
        }
      }
      await fs.access(file, fs.constants.X_OK);
      return file;
    } catch {
      /* Not installed in a supported system location. */
    }
  }
  return null;
}

function launchEnv(env = process.env) {
  const allowed = [
    "HOME",
    "USER",
    "LOGNAME",
    "DISPLAY",
    "XAUTHORITY",
    "WAYLAND_DISPLAY",
    "XDG_RUNTIME_DIR",
    "DBUS_SESSION_BUS_ADDRESS",
    "LANG",
    "LC_ALL",
    "TMPDIR",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "APPDATA",
    "LOCALAPPDATA",
    "SystemRoot",
    "WINDIR",
  ];
  return {
    ...Object.fromEntries(
      allowed.filter((k) => env[k]).map((k) => [k, env[k]]),
    ),
    PATH:
      process.platform === "win32"
        ? "C:\\Windows\\System32;C:\\Windows"
        : "/usr/bin:/bin",
  };
}
function start(exe, args, cwd, cleanup) {
  return new Promise((resolve, reject) => {
    if (process.getuid?.() === 0)
      return reject(new Error("Run as a regular user"));
    const child = spawn(exe, args, {
      cwd,
      env: launchEnv(),
      shell: false,
      stdio: "ignore",
      windowsHide: true,
      detached: true,
    });
    child.once("error", reject);
    if (cleanup) child.once("exit", cleanup);
    child.once("spawn", () => {
      child.unref();
      resolve();
    });
  });
}

function digest(bytes) {
  return createHash("sha256").update(bytes).digest("hex");
}
// Called only AFTER archive verification. No archive name becomes a disk path.
function readJar(bytes) {
  const key = "ImageJ/ij.jar";
  const jar = unzipSync(bytes, {
    filter: (entry) =>
      entry.name === key && entry.originalSize <= 8 * 1024 * 1024,
  })[key];
  if (
    !jar ||
    jar.length > 8 * 1024 * 1024 ||
    !Buffer.from(jar.subarray(0, 4)).equals(Buffer.from("PK\x03\x04"))
  )
    throw new Error("Missing ImageJ");
  return jar;
}
async function download(pin, request) {
  const response = await request(pin.url, {
    redirect: "error",
    credentials: "omit",
    signal: AbortSignal.timeout(60000),
  });
  if (
    response.status !== 200 ||
    Number(response.headers.get("content-length")) > maxBytes
  ) {
    await response.body?.cancel();
    throw new Error("Download failed");
  }
  const chunks = [];
  let size = 0;
  for await (const chunk of response.body) {
    size += chunk.length;
    if (size > maxBytes) throw new Error("Too large");
    chunks.push(chunk);
  }
  const data = Buffer.concat(chunks, size);
  if (digest(data) !== pin.sha256) throw new Error("Checksum failed");
  readJar(data);
  return data;
}
async function stat(file) {
  try {
    return await fs.lstat(file);
  } catch (err) {
    if (err.code !== "ENOENT") throw err;
    return null;
  }
}
async function inspect(folder, file, pins) {
  const root = await stat(folder);
  if (!root) return { status: "absent" };
  if (
    !root.isDirectory() ||
    (process.platform !== "win32" &&
      (root.uid !== process.getuid() || root.mode & 0o022))
  )
    throw new Error("Unsafe folder");
  const s = await stat(file);
  if (!s) return { status: "absent" };
  if (!s.isFile() || s.nlink !== 1) throw new Error("Unsafe archive");
  if (s.size > maxBytes) return { status: "damaged" };
  const data = await fs.readFile(file);
  const hash = digest(data);
  const pin = pins.find((p) => p.sha256 === hash);
  return pin
    ? {
        status: pin === pins[0] ? "current" : "update",
        version: pin.version,
        data,
      }
    : { status: "damaged" };
}
async function launchImageJ(folder, data, exe, start) {
  const jar = readJar(data);
  const cwd = await fs.mkdtemp(path.join(folder, "session-"));
  const file = path.join(cwd, "ij.jar");
  const cleanup = async () => {
    await fs.unlink(file).catch(() => {});
    await fs.rmdir(cwd).catch(() => {});
  };
  try {
    await fs.writeFile(file, jar, { flag: "wx", mode: 0o600 });
    if (digest(await fs.readFile(file)) !== digest(jar))
      throw new Error("Write failed");
    await start(exe, ["-jar", file, "-ijpath", cwd], cwd, cleanup);
  } catch (e) {
    await cleanup();
    throw e;
  }
}
async function confirm(ctx, verb, name, detail) {
  const result = await ctx.dialog.showMessageBox(ctx.win, {
    type: "question",
    buttons: ["Cancel", verb],
    cancelId: 0,
    defaultId: 0,
    noLink: true,
    message: `${verb} ${name}?`,
    detail,
  });
  return result.response === 1;
}
const invalid = { error: "Unsupported action or app. Rescan and try again." };
const cancelled = { cancelled: true };
const launchNote =
  "No project data is passed. This app runs as your user, outside Fieldkit, and may access files or the network. Only launch apps you trust.";
function createHandler({ pins, request, locate, start }) {
  let busy = false;
  const latest = pins[0];
  return async function handle(op, args, ctx) {
    if (
      typeof op !== "string" ||
      !Array.isArray(args) ||
      args.length !== (op === "list" ? 0 : 1)
    )
      return invalid;
    if (busy)
      return {
        error: "Another app operation is in progress. Try again shortly.",
      };
    busy = true;
    try {
      const folder = path.join(ctx.dir, "portable-imagej"),
        file = path.join(folder, "imagej.zip");
      const check = () => inspect(folder, file, pins);
      if (op === "list") {
        const { status, version } = await check().catch(() => ({
          status: "blocked",
        }));
        const apps = await Promise.all(
          local.map(async ({ id, name, use }) => ({
            id,
            name,
            use,
            executable: await locate(id),
          })),
        );
        return {
          apps,
          managed: {
            status,
            version,
            available: latest.version,
            sha256: latest.sha256,
            source: new URL(latest.url).hostname,
            java: await locate("java"),
          },
        };
      }
      const id = args[0];
      if (id !== "imagej") {
        const app = local.find((a) => a.id === id);
        if (!app || op !== "launch") return invalid;
        const exe = await locate(id);
        if (!exe) return invalid;
        if (
          !(await confirm(ctx, "Launch", app.name, `${exe}\n\n${launchNote}`))
        )
          return cancelled;
        if ((await locate(id)) !== exe) return invalid;
        await start(exe, [], path.dirname(exe));
        return { ok: true };
      }
      const { status } = await check();
      if (op === "launch") {
        const java = await locate("java");
        if (status !== "current" || !java) return invalid;
        if (
          !(await confirm(
            ctx,
            "Launch",
            `ImageJ ${latest.version}`,
            `Verified Fieldkit copy using ${java}\n\n${launchNote}`,
          ))
        )
          return cancelled;
        const checked = await check();
        if (checked.status !== "current" || (await locate("java")) !== java)
          return invalid;
        await launchImageJ(folder, checked.data, java, start);
        return { ok: true };
      }
      if (op === "remove" && status !== "absent") {
        if (
          !(await confirm(
            ctx,
            "Remove",
            "portable ImageJ",
            "Delete only the Fieldkit archive. Projects, system software and any running sessions are unaffected.",
          ))
        )
          return cancelled;
        if ((await check()).status !== status) return invalid;
        await fs.unlink(file);
        return (await check()).status === "absent" ? { ok: true } : invalid;
      }
      if (
        op !==
        { absent: "install", update: "update", damaged: "repair" }[status]
      )
        return invalid;
      const verb = op[0].toUpperCase() + op.slice(1);
      if (
        !(await confirm(
          ctx,
          verb,
          `portable ImageJ ${latest.version}`,
          `Download from ${latest.url} (up to 16 MiB, free, no account). The host sees your IP. No project files are sent. Save only in Fieldkit’s profile, replacing any previous managed archive. Java is separate.\n\nSHA-256: ${latest.sha256}`,
        ))
      )
        return cancelled;
      let data;
      try {
        data = await download(latest, request);
      } catch {
        return {
          error:
            "ImageJ download or verification failed. Check your connection and Fieldkit version. No archive was replaced.",
        };
      }
      await fs.mkdir(folder, { recursive: true, mode: 0o700 });
      if ((await check()).status !== status) return invalid;
      const tmp = path.join(folder, randomUUID() + ".part");
      try {
        await fs.writeFile(tmp, data, { flag: "wx", mode: 0o600 });
        if (digest(await fs.readFile(tmp)) !== latest.sha256)
          throw new Error("Write failed");
        await fs.rename(tmp, file);
      } finally {
        await fs.unlink(tmp).catch(() => {});
      }
      return (await check()).status === "current" ? { ok: true } : invalid;
    } catch {
      return {
        error:
          "Cannot complete this action. Check app availability and profile permissions, then rescan.",
      };
    } finally {
      busy = false;
    }
  };
}
module.exports = {
  handle: createHandler({ pins: releases, request: fetch, locate, start }),
  createHandler,
  readJar,
  launchEnv,
};
