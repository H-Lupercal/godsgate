(() => {
  const pages = (window.dyohelixPages = window.dyohelixPages || {});
  function add(parent, tag, text = "", className = "") {
    const item = document.createElement(tag);
    item.textContent = text;
    item.className = className;
    parent.append(item);
    return item;
  }
  pages.apps = async (root, kit) => {
    const content = add(root, "div");
    add(content, "h2", "Desktop apps");
    add(
      content,
      "p",
      "Open a tool without sending it your project. Apps run outside dyohelix with your permissions and can use the network.",
    );
    const bar = add(content, "div", "", "controls");
    const status = add(bar, "span", "", "hint");
    status.setAttribute("role", "status");
    const panel = add(content, "div");
    let busy = false;
    function button(parent, label, op, id, primary = false) {
      const b = add(parent, "button", label, primary ? "primary" : "");
      b.type = "button";
      b.addEventListener("click", () => run(op, id));
      return b;
    }
    button(bar, "Rescan & check updates", "list");
    function render({ managed: m, apps }) {
      panel.replaceChildren();
      const box = add(panel, "section", "", "box");
      add(box, "span", "Managed by dyohelix", "eyebrow");
      add(box, "h3", `ImageJ ${m.available} · Portable`);
      add(
        box,
        "p",
        {
          absent:
            "Not installed. Inspect images with the standalone ImageJ core.",
          current:
            "Verified · Matches the release bundled in dyohelix’s update list.",
          update: `Installed: ${m.version}. Update to ${m.available} before launching.`,
          damaged:
            "Verification failed. Repair replaces the unrecognized archive with a verified copy.",
          blocked:
            "Cannot verify this folder. Check profile permissions and remove any links before retrying.",
        }[m.status],
      );
      add(
        box,
        "p",
        m.java
          ? `Java detected: ${m.java}`
          : "Launch requires a desktop Java runtime in a supported system location. None detected. Java is not included.",
        "hint",
      );
      add(
        box,
        "p",
        `Free download from ${m.source} after confirmation (up to 16 MiB). No account or upload. Updates are checked offline against dyohelix’s list, not the latest upstream release.`,
        "hint",
      );
      const info = add(box, "details");
      add(info, "summary", "Verification details");
      add(info, "p", `Expected SHA-256: ${m.sha256}`, "hint");
      const actions = add(box, "div", "", "controls");
      if (m.status === "current" && m.java)
        button(actions, "Launch ImageJ", "launch", "imagej", true);
      if (m.status === "absent")
        button(actions, "Install ImageJ", "install", "imagej", true);
      if (m.status === "update")
        button(actions, "Update ImageJ", "update", "imagej", true);
      if (m.status === "damaged")
        button(actions, "Repair ImageJ", "repair", "imagej", true);
      if (["current", "update", "damaged"].includes(m.status))
        button(actions, "Remove copy", "remove", "imagej");
      const system = add(panel, "section", "", "box");
      add(system, "h3", "System installations");
      add(
        system,
        "p",
        "Only predefined locations are checked. A match is not a publisher signature. Update or remove these apps through your system.",
        "hint",
      );
      for (const app of apps) {
        const row = add(system, "div", "", "controls");
        add(row, "strong", app.name);
        add(row, "span", app.use, "hint");
        if (app.executable) {
          add(row, "span", app.executable, "hint");
          button(row, `Launch ${app.name}`, "launch", app.id);
        } else add(row, "span", "Not detected", "hint");
      }
    }
    async function run(op, id) {
      if (busy) return;
      busy = true;
      const disable = (value) =>
        content.querySelectorAll("button").forEach((b) => (b.disabled = value));
      disable(true);
      status.textContent =
        op === "list"
          ? "Checking local apps…"
          : "Awaiting confirmation or completing action…";
      try {
        let message = "Local scan complete.";
        if (op !== "list") {
          const result = await kit.call(op, id);
          if (!content.isConnected) return;
          message =
            result.error ||
            (result.cancelled
              ? "Cancelled."
              : op === "launch"
                ? "Launch requested."
                : op === "remove"
                  ? "Managed copy removed."
                  : "ImageJ saved and verified.");
        }
        const result = await kit.call("list");
        if (!content.isConnected) return;
        if (result.error) {
          status.textContent = result.error;
          return;
        }
        render(result);
        status.textContent = message;
      } catch {
        status.textContent = "Could not complete the app check. Try rescan.";
      } finally {
        busy = false;
        disable(false);
      }
    }
    await run("list");
  };
})();
