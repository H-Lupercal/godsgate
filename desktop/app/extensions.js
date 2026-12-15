(() => {
  window.dyohelixPages = window.dyohelixPages || {};
  window.dyohelixPages.extensions = async (root, kit) => {
    function add(parent, tag, text = "", className = "") {
      const node = document.createElement(tag);
      node.textContent = text;
      node.className = className;
      parent.append(node);
      return node;
    }
    const panel = add(root, "div", "", "ext-panel");
    add(panel, "h2", "Community extensions");
    add(
      panel,
      "p",
      "Add reference links to Find a tool, follow tutorials or save note templates. Extensions are local to this device and available across projects.",
    );
    const box = add(panel, "section", "", "box");
    add(box, "h3", "Import a manifest");
    add(
      box,
      "p",
      "Use a JSON file up to 64 KiB or start with an example. Review the content before installing. Do not include secrets or private data.",
      "hint",
    );
    const controls = add(box, "div", "", "controls");
    const file = add(box, "input");
    file.type = "file";
    file.accept = ".json,application/json";
    file.hidden = true;
    const editor = add(box, "textarea");
    editor.placeholder = "Paste a dyohelix extension JSON manifest";
    editor.setAttribute("aria-label", "Extension JSON");
    editor.rows = 5;
    editor.maxLength = 65536;
    editor.spellcheck = false;
    const actions = add(box, "div", "", "controls");
    const preview = add(box, "div");
    const status = add(panel, "p", "", "ext-error");
    status.setAttribute("role", "alert");
    const installed = add(panel, "section");
    function fail(message) {
      if (!panel.isConnected) return;
      status.textContent = message;
      kit.notice(message);
    }
    async function call(...args) {
      const result = await kit.call(...args);
      if (result?.error) {
        fail(result.error);
        return null;
      }
      return result;
    }
    function button(parent, label, action, primary = false) {
      const b = add(parent, "button", label, primary ? "primary" : "");
      b.type = "button";
      b.addEventListener("click", async () => {
        b.disabled = true;
        status.textContent = "";
        try {
          await action();
        } catch {
          fail("Could not complete that action. Check the file or try again.");
        } finally {
          b.disabled = false;
        }
      });
      return b;
    }
    function contents(parent, pack, active) {
      add(
        parent,
        "p",
        pack.tools.length
          ? "Permission: external links. Each visit requires approval. Sites receive your IP and browser data; accounts and fees are unknown."
          : "Offline only · No external links.",
        "hint",
      );
      for (const tool of pack.tools) {
        const item = add(parent, "div", "", "ext-item");
        add(item, "strong", `${tool.name} · ${tool.area}`);
        add(item, "p", tool.use);
        add(item, "p", tool.url, "hint");
        if (active)
          button(item, "Open in browser…", () => call("open", tool.name));
      }
      for (const tutorial of pack.tutorials) {
        const item = add(parent, "div", "", "ext-item");
        add(item, "strong", `Tutorial · ${tutorial.title}`);
        const steps = add(item, "ol");
        for (const step of tutorial.steps) add(steps, "li", step);
      }
      pack.presets.forEach((preset, index) => {
        const item = add(parent, "div", "", "ext-item");
        add(item, "strong", `Preset · ${preset.title}`);
        add(item, "pre", preset.text);
        if (active)
          button(item, "Save text to project", async () => {
            const saved = await kit.save(
              `${pack.id}-preset-${index + 1}.txt`,
              preset.text,
              {
                extension: pack.id,
                version: pack.version,
                preset: preset.title,
              },
            );
            if (saved && panel.isConnected) kit.notice(`Saved ${saved.name}`);
          });
      });
    }
    async function change(op, value) {
      const result = await call(op, value);
      if (!panel.isConnected || !result?.ok) return;
      if (op === "install") {
        editor.value = "";
        preview.replaceChildren();
        kit.notice("Extension installed");
      }
      await refresh();
    }
    async function refresh() {
      const rows = await call("installed");
      if (!panel.isConnected || !rows) return;
      installed.replaceChildren();
      add(installed, "h2", `Installed (${rows.length})`);
      if (!rows.length)
        add(
          installed,
          "p",
          "No extensions yet. Try Bird count notebook for an offline example.",
          "hint",
        );
      for (const { pack, enabled } of rows) {
        const item = add(installed, "article", "", "box");
        add(item, "h3", pack.name);
        add(
          item,
          "div",
          `${enabled ? "Enabled" : "Disabled"} · ${pack.id} · v${pack.version}`,
          "hint",
        );
        const buttons = add(item, "div", "", "controls");
        button(buttons, enabled ? "Disable" : "Enable…", () =>
          change(enabled ? "disable" : "enable", pack.id),
        );
        button(buttons, "Export JSON", async () => {
          const raw = await call("export", pack.id);
          if (raw && panel.isConnected)
            await kit.export(`extension-${pack.id}.json`, raw);
        });
        button(buttons, "Remove…", () => change("remove", pack.id));
        const details = add(item, "details");
        add(
          details,
          "summary",
          `${pack.tools.length} links · ${pack.tutorials.length} tutorials · ${pack.presets.length} presets`,
        );
        details.open = enabled;
        contents(details, pack, enabled);
      }
    }
    async function review(raw) {
      preview.replaceChildren();
      status.textContent = "";
      editor.value = raw;
      const pack = await call("review", raw);
      if (!pack || !panel.isConnected || editor.value !== raw) return;
      preview.replaceChildren();
      add(preview, "h3", `Review · ${pack.name}`);
      add(
        preview,
        "p",
        `${pack.id} · v${pack.version} · Unverified community content`,
        "hint",
      );
      add(
        preview,
        "p",
        "No code, file access or automatic requests. Check instructions and destinations yourself.",
      );
      contents(preview, pack, false);
      button(preview, "Install…", () => change("install", raw), true);
    }
    editor.addEventListener("input", () => {
      preview.replaceChildren();
      status.textContent = "";
    });
    file.addEventListener("change", async () => {
      const [chosen] = file.files;
      file.value = "";
      if (!chosen) return;
      preview.replaceChildren();
      if (chosen.size > 65536) return fail("Choose a JSON file up to 64 KiB.");
      try {
        const raw = new TextDecoder("utf-8", { fatal: true }).decode(
          await chosen.arrayBuffer(),
        );
        if (panel.isConnected) await review(raw);
      } catch {
        fail("Choose a readable UTF-8 JSON file.");
      }
    });
    try {
      const templates = await call("templates");
      if (!templates || !panel.isConnected) return;
      button(controls, "Import JSON…", () => file.click());
      for (const example of templates.examples)
        button(controls, example.name, () =>
          review(JSON.stringify(example, null, 2)),
        );
      button(actions, "Review permissions", () => review(editor.value), true);
      button(actions, "Export schema", () =>
        kit.export(
          "dyohelix-extension.schema.json",
          JSON.stringify(templates.schema, null, 2),
        ),
      );
      await refresh();
    } catch {
      fail("Could not load local extensions.");
    }
  };
})();
