import { packager } from "@electron/packager";
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
const platform = process.platform,
  arch = process.arch;
const pkg = JSON.parse(fs.readFileSync("package.json", "utf8"));
const [folder] = await packager({
  dir: ".",
  out: "out",
  name: "dyohelix",
  arch,
  platform,
  appBundleId: "org.hlupercal.dyohelix",
  electronVersion: pkg.devDependencies.electron,
  asar: true,
  prune: false,
  ignore: /^\/(?!app(?:\/|$)|package\.json$)/,
  icon: path.resolve("app/icon"),
  overwrite: true,
});
const base = path.basename(folder),
  cwd = path.resolve("out");
const mac = platform === "darwin";
const exe = path.join(
  folder,
  mac
    ? "dyohelix.app/Contents/MacOS/dyohelix"
    : platform === "linux"
      ? "dyohelix"
      : "dyohelix.exe",
);
if (mac)
  execFileSync("codesign", [
    "--force",
    "--deep",
    "--sign",
    "-",
    path.join(folder, "dyohelix.app"),
  ]);
execFileSync(exe, ["--dyohelix-smoke"], { timeout: 75000, stdio: "inherit" });
console.log("Packaged smoke passed", exe);
if (mac)
  execFileSync(
    "ditto",
    [
      "-c",
      "-k",
      "--keepParent",
      `${base}/dyohelix.app`,
      `dyohelix-macOS-${arch}.zip`,
    ],
    { cwd },
  );
else if (platform === "win32")
  execFileSync("7z", ["a", `dyohelix-Windows-${arch}.zip`, base], { cwd });
else
  execFileSync("tar", ["-czf", `dyohelix-Linux-${arch}.tar.gz`, base], { cwd });
