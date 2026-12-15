(() => {
  function fit(model, hardware) {
    const estimate =
      hardware.ram < model.ram * 1e9
        ? "Below RAM guide"
        : hardware.free < (model.gb + 1) * 1e9
          ? "Free RAM tight"
          : "Likely fits RAM";
    return (
      estimate +
      (hardware.disk != null && hardware.disk < (model.gb + 1) * 1e9
        ? " · Check disk space"
        : "")
    );
  }
  if (typeof module !== "undefined") module.exports = { fit };
  if (typeof window === "undefined") return;
  const gb = (n) => `${(n / 1e9).toFixed(1)} GB`;
  async function photo(bytes) {
    const data = new Uint8Array(bytes);
    const type =
      data[0] === 255 && data[1] === 216
        ? "image/jpeg"
        : data[0] === 137 && data[1] === 80
          ? "image/png"
          : null;
    if (!type) throw Error("format");
    const bitmap = await createImageBitmap(new Blob([data], { type }));
    try {
      const scale = Math.min(1, 1024 / Math.max(bitmap.width, bitmap.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(bitmap.width * scale));
      canvas.height = Math.max(1, Math.round(bitmap.height * scale));
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "white";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      return canvas.toDataURL("image/png").split(",")[1];
    } finally {
      bitmap.close();
    }
  }
  window.FieldkitPages = window.FieldkitPages || {};
  window.FieldkitPages.models = async (root, kit) => {
    function add(parent, tag, text = "", className = "") {
      const el = document.createElement(tag);
      if (className) el.className = className;
      el.textContent = text;
      parent.append(el);
      return el;
    }
    const panel = add(root, "div", "", "model-panel");
    function button(parent, title, fn, style = "") {
      const b = add(parent, "button", title, style);
      b.type = "button";
      b.addEventListener("click", async () => {
        b.disabled = true;
        try {
          await fn();
        } catch {
          if (panel.isConnected)
            kit.notice(
              "Could not complete that action. Check the input and try again.",
            );
        } finally {
          b.disabled = false;
        }
      });
      return b;
    }
    add(panel, "h2", "Offline image tools");
    add(
      panel,
      "p",
      "Built in · CPU only · no model download, account or network. Use a labeled photo to separate leaf pixels or cluster the dominant colors of a specimen.",
      "hint",
    );
    const built = add(panel, "div", "", "controls");
    for (const tool of ["Leaf mask", "Specimen palette"])
      button(built, tool, () => kit.open(tool));
    const area = add(panel, "section", "", "box");
    add(area, "h2", "Ollama models");
    let hardware = await kit.call("info");
    if (!panel.isConnected) return;
    const spec = add(area, "p");
    const endpoint = add(area, "p", "", "hint");
    function hardwareSummary() {
      spec.textContent = `${hardware.system} · ${hardware.cpu} · ${hardware.threads} logical CPUs · ${gb(hardware.ram)} RAM (${gb(hardware.free)} free)${hardware.disk == null ? "" : ` · ${gb(hardware.disk)} free on home volume`} · Display adapter: ${hardware.gpu || "unknown"}`;
      endpoint.textContent = `Start a trusted Ollama service separately${hardware.port ? ` on 127.0.0.1:${hardware.port}` : ""}. Detect checks local tags only. Change the port in Connections. CPU inference can be slow; GPU support and VRAM are not verified.`;
    }
    hardwareSummary();
    const actions = add(area, "div", "", "controls");
    button(actions, "Detect Ollama", scan, "primary");
    button(actions, "Connections", () => kit.go("connections"));
    const inventory = add(
      area,
      "p",
      "Not checked yet. You can browse the catalog offline.",
      "hint",
    );
    inventory.setAttribute("role", "status");
    add(
      area,
      "p",
      "Downloads use the online Ollama registry. Data charges may apply. Check the license and storage on the actual model drive first. Sizes and RAM guides are estimates, not guarantees. Installed models can run offline without a hosted API fee.",
      "hint",
    );
    const transfer = add(area, "div");
    const status = add(transfer, "p");
    status.setAttribute("role", "status");
    const bar = add(transfer, "progress");
    bar.setAttribute("aria-label", "Current layer");
    const stop = button(transfer, "Cancel download", async () => {
      const result = await kit.call("cancel", job.name);
      if (result.error) kit.notice(result.error);
      else updateJob(result);
    });
    let job = {},
      timer,
      models = null;
    const cards = add(area, "div", "", "model-grid");
    async function scan() {
      inventory.textContent = "Checking local service…";
      const info = await kit.call("info");
      const result = await kit.call("scan");
      if (!panel.isConnected) return;
      hardware = info;
      hardwareSummary();
      models = result.models || null;
      const other =
        models?.filter(
          (m) => !hardware.catalog.some((c) => c.name === m.name),
        ) || [];
      inventory.textContent =
        result.error ||
        `Connected · ${models.length} local tags. ${
          other.length
            ? "Outside this catalog (read only): " +
              other
                .slice(0, 12)
                .map((m) => m.name)
                .join(", ") +
              (other.length > 12 ? "…" : "")
            : ""
        }`;
      render();
    }
    function updateJob(next) {
      if (!panel.isConnected) return;
      clearTimeout(timer);
      job = next;
      const active = job.status === "downloading";
      transfer.hidden = !job.status;
      bar.hidden = stop.hidden = !active;
      if (active) {
        if (job.total) {
          bar.max = job.total;
          bar.value = job.completed;
        } else bar.removeAttribute("value");
        status.textContent = `${job.name} · ${job.phase}${job.total ? ` · current layer ${Math.floor((100 * job.completed) / job.total)}% (${gb(job.completed)} / ${gb(job.total)})` : ""}. Keep Fieldkit open. You can leave this page.`;
        timer = setTimeout(async () => {
          if (!panel.isConnected) return;
          try {
            const next = await kit.call("progress");
            if (job.status !== "downloading" || !panel.isConnected) return;
            updateJob(next);
            if (next.status === "installed") await scan();
          } catch {
            if (panel.isConnected)
              status.textContent =
                "Progress unavailable. Reopen Models to reconnect.";
          }
        }, 800);
      } else {
        status.textContent = job.status
          ? `${job.name} · ${{ installed: "Installation verified.", cancelled: "Request stopped. Ollama may retain partial layers. Detect again before retrying.", failed: "Not verified. Check the network, free space and Ollama version. Detect again to retry." }[job.status]}`
          : "";
        render();
      }
    }
    async function manage(op, model) {
      const res = await kit.call(op, model.name);
      if (!panel.isConnected || res.cancelled) return;
      if (res.error) return kit.notice(res.error);
      if (op === "pull") {
        updateJob(res);
        render();
      } else {
        updateJob({});
        await scan();
        kit.notice(`${model.name} removed.`);
      }
    }
    function runner(card, m) {
      const field = add(card, m.vision ? "select" : "textarea");
      field.setAttribute(
        "aria-label",
        m.vision ? "Project photo" : "Field observations",
      );
      if (m.vision) {
        const photos = kit.project.files.filter(
          (f) => /\.(png|jpe?g)$/i.test(f.name) && f.size <= 12 * 1024 ** 2,
        );
        add(
          field,
          "option",
          photos.length
            ? "Choose project photo…"
            : "Import a PNG or JPEG first",
        ).value = "";
        for (const f of photos) add(field, "option", f.name).value = f.id;
        add(
          card,
          "p",
          "PNG or JPEG ≤12 MiB. Only a resized copy (up to 1024 px) goes to local Ollama.",
          "hint",
        );
        if (!photos.length)
          button(card, "Go to projects", () => kit.go("projects"));
      } else {
        field.maxLength = 4000;
        field.rows = 3;
        field.placeholder =
          "Paste field observations to summarize (up to 4,000 characters).";
      }
      const row = add(card, "div", "", "controls");
      const out = add(card, "div", "", "model-result");
      out.setAttribute("role", "status");
      button(
        row,
        m.vision ? "Describe photo" : "Summarize notes",
        async () => {
          const value = field.value.trim();
          if (!value)
            return kit.notice(
              m.vision ? "Choose a photo first." : "Enter field notes first.",
            );
          out.textContent = "Preparing local run…";
          try {
            const input = m.vision ? await photo(await kit.read(value)) : value;
            if (!card.isConnected) return;
            out.textContent = "Waiting for local model…";
            const result = await kit.call("run", m.name, input);
            if (!card.isConnected) return;
            out.textContent =
              result.error ||
              (result.cancelled
                ? "Cancelled."
                : "Draft · verify against the original observations.");
            if (result.text) {
              add(out, "p", result.text);
              button(out, "Save draft to project", async () => {
                await kit.save("observation-draft.txt", result.text, {
                  model: m.name,
                  task: m.vision ? "Photo description" : "Field summary",
                });
                kit.notice("Draft saved.");
              });
            }
          } catch {
            out.textContent =
              "Could not process input. Check the file or local service.";
          }
        },
        "primary",
      );
      button(row, "Remove…", () => manage("delete", m));
    }
    function render() {
      cards.replaceChildren();
      for (const m of hardware.catalog) {
        const installed = models?.find((i) => i.name === m.name);
        const card = add(cards, "section", "", "model-card");
        add(card, "strong", `${m.vision ? "Vision" : "Text"} · ${m.name}`);
        add(card, "p", m.use);
        add(
          card,
          "p",
          `${installed ? (installed.size ? gb(installed.size) + " installed" : "Installed") : `~${m.gb} GB download`} · ${m.ram} GB RAM guide · ${fit(m, hardware)}`,
          "hint",
        );
        add(card, "p", m.license, "hint");
        if (job.status === "downloading") {
          add(
            card,
            "p",
            m.name === job.name
              ? "Downloading…"
              : "Available after this download.",
            "hint",
          );
        } else if (installed) runner(card, m);
        else if (models) button(card, "Download…", () => manage("pull", m));
        else add(card, "p", "Detect Ollama to manage.", "hint");
      }
    }
    updateJob(await kit.call("progress"));
    if (job.status === "downloading") render();
  };
})();
