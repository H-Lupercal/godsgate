(() => {
  const panel = $("#chatPanel"),
    backend = $("#chatBackend"),
    log = $("#chatLog"),
    review = $("#taskReview"),
    box = $("#message"),
    send = $("#sendChat");
  const excerpt = $("#attachment pre");
  $("#dropPreview").onclick = () => (excerpt.textContent = "");
  $("#previewResult").onclick = () => {
    if (!lastResult) return toast("Run a tool first.");
    excerpt.textContent = JSON.stringify(lastResult).slice(0, 1100);
  };
  $("#previewFile").onclick = async () => {
    const k = await Workbench.context();
    if (
      !k.file ||
      !["csv", "tsv", "txt", "json", "md", "ris", "bib"].includes(k.file.kind)
    )
      return toast("Open a project text file first.");
    excerpt.textContent = (await k.text(k.file.id)).slice(0, 1100);
  };
  let generation = 0,
    busy = false;
  $("#chatToggle").insertAdjacentHTML("afterbegin", icon(15));
  const note = (text, style = "") => {
    const p = document.createElement("p");
    p.textContent = text;
    p.className = style;
    log.append(p);
    log.scrollTop = log.scrollHeight;
    return p;
  };
  function toggle(on) {
    panel.hidden = !on;
    $("#chatToggle").setAttribute("aria-expanded", on);
    if (on) box.focus();
  }
  $("#chatToggle").onclick = () => toggle(panel.hidden);
  $("#hideChat").onclick = () => toggle(false);
  function lock(on) {
    busy = on;
    backend.disabled = box.disabled = send.disabled = on;
    $("#commands").disabled = on;
    if (!on && !panel.hidden) box.focus();
  }
  function examples() {
    const el = document.createElement("div");
    el.className = "suggestions";
    const local = backend.value === "local";
    for (const s of local
      ? [
          "/analyze summary",
          "/analyze scatter",
          "/save last",
          "/provider Biohub",
          "/run GBIF | Quercus robur",
          "/favorite GBIF",
          "/demo Specimen palette",
          "/search microscopy",
          "/page connections",
          "/export last",
        ]
      : [
          "Find tools for plant photography and favorite the best two.",
          "Look up Quercus robur in GBIF.",
          "Open Biohub and show me CELLxGENE Census.",
        ]) {
      const b = document.createElement("button");
      b.textContent = s;
      b.onclick = () => {
        box.value = s;
        box.focus();
      };
      el.append(b);
    }
    log.append(el);
    log.scrollTop = log.scrollHeight;
  }
  function reset() {
    generation++;
    excerpt.textContent = "";
    $("#attachment").open = false;
    $("#attachment").hidden = backend.value === "local";
    review.replaceChildren();
    log.replaceChildren();
    box.value = "";
    lock(false);
    const local = backend.value === "local";
    $("#chatHint").textContent = local
      ? "Slash commands stay local. Online actions require approval."
      : "Sends your messages, recent chat and public catalog to the selected CLI. Charges may apply. Never paste secrets.";
    note(
      local
        ? "Choose a signed-in CLI for AI chat or run a local command. I’ll show the exact actions before making changes."
        : "Ask me to find tools, run lookups or organize favorites. Results stay in dyohelix.",
    );
    examples();
  }
  $("#newChat").onclick = backend.onchange = () => {
    api("clearChat");
    reset();
  };
  $("#commands").onclick = examples;
  reset();
  function updateAgents(ids) {
    const previous = backend.value;
    backend.options.length = 1;
    for (const [id, label] of [
      ["codex", "Codex"],
      ["claude", "Claude Code"],
    ]) {
      const o = new Option(
        label + (ids.includes(id) ? "" : " · not found"),
        id,
      );
      o.disabled = !ids.includes(id);
      backend.add(o);
    }
    if (ids.includes(previous)) backend.value = previous;
    else if (previous !== "local") reset();
    $("#manageAgents").textContent = ids.length
      ? "Manage agents"
      : "Connect Codex or Claude Code";
  }
  $("#manageAgents").onclick = () => {
    toggle(false);
    show("connections");
  };
  window.addEventListener("cliRefresh", (e) => updateAgents(e.detail));
  api("chatAgents").then(updateAgents);
  function describe([op, n, arg]) {
    if (op === "workflow")
      return `Save workflow to ${scope.project.name} (no execution): ${n}`;
    if (op === "analyze")
      return `Local ${n}: ${scope?.file?.name || "no selected file"} in ${scope?.project.name}`;
    if (op === "save" || op === "note")
      return `Write to ${scope?.project.name}: ${op === "note" ? n : pendingResult?.tool || "preceding lookup result (requires a successful run)"}`;
    if (op === "configure") return `Use Ollama model ${arg} at 127.0.0.1:${n}`;
    if (op === "website")
      return `Open browser: ${n} · ${new URL(tool(n).url).hostname}`;
    if (op === "run")
      return `Send “${arg}” to ${act(n)[0] === "Loopback" ? "local Ollama" : act(n)[0]} via ${n}${state.keys.includes(n) ? " (uses saved key; fees may apply)" : ""}`;
    if (op === "export")
      return "Save the last displayed result via file picker";
    return `${op[0].toUpperCase() + op.slice(1)}: ${n}`;
  }
  let scope, pendingResult;
  async function perform([op, n, arg]) {
    if (scope && (await Workbench.context()).project.id !== scope.project.id)
      throw Error("Project changed. Review the task again.");
    switch (op) {
      case "workflow": {
        const f = await scope.save("Agent.flow.json", n, {
          source: "Approved chat template",
        });
        await show("flows", f.id);
        return "Draft saved. Select an input before running.";
      }
      case "recommend":
        return window
          .dyohelixRank(n, state.catalog)
          .slice(0, 5)
          .map((t) => t.name)
          .join(", ");
      case "save":
        return (await Workbench.store(pendingResult)).name;
      case "note":
        return (
          await scope.save("Research note.txt", n, {
            source: "Approved chat note",
          })
        ).name;
      case "analyze": {
        if (!scope.file) throw Error("Select a file in Projects first.");
        const f = scope.file;
        if (n === "workflow" || n === "view")
          return show(n === "view" ? "viewers" : "flows", f.id);
        const rows = await scope.table(f.id),
          stats = FieldAnalysis.profile(rows);
        const output = await scope.save(
          n === "summary" ? "Table summary.csv" : "Scatter plot.svg",
          n === "summary" ? scope.csv(stats) : FieldAnalysis.figure(rows),
          {
            input: f.sha256,
            analysis: n,
            source: "Approved agent action",
            rows: rows.length,
          },
        );
        await show("projects", output.id);
        return (
          `${output.name} · ${rows.length} rows. ` +
          JSON.stringify(stats.slice(0, 4)).slice(0, 700)
        );
      }
      case "favorite":
      case "unfavorite":
        await refresh();
        if (has(n) !== (op === "favorite")) await api("favorite", n);
        await refresh();
        if (section === "saved") list();
        else
          document.querySelectorAll(".pick").forEach((b) => {
            if (b.dataset.name === n)
              b.nextElementSibling.setAttribute("aria-pressed", has(n));
          });
        return;
      case "page":
        return show(n);
      case "provider":
        return show("providers", null, n);
      case "visit":
        return show("library", n);
      case "website":
        return api("external", n);
      case "configure": {
        const port = Number(n);
        if (!(await api("models", port)).includes(arg))
          throw Error("Model not found on that port.");
        await api("configure", port, arg);
        return show("connections");
      }
      case "record":
        await api("record", n === "on");
        return show("history");
      case "search":
        await show("library");
        $("#search").value = n;
        list(true);
        return $("#count").textContent;
      case "export":
        if (!lastResult) throw Error("Run a tool first.");
        if (!(await api("export", JSON.stringify(lastResult))))
          throw Error("Save canceled.");
        return;
      case "demo":
        await show("library", n);
        await imageTool(n, true);
        if (!$("#photo")) throw Error("Image unavailable.");
        return n === "Leaf mask"
          ? "Choose leaf and background pixels in the tool."
          : "Palette ready.";
      case "run": {
        await show("library", n);
        if (!$("#query")) throw Error("Set up this tool in Connections first.");
        $("#query").value = arg;
        const value = await submit(n, arg);
        if (value === undefined)
          throw Error("Lookup failed. Check the tool panel.");
        pendingResult = lastResult = { tool: n, results: value };
        return JSON.stringify(value, null, 2).slice(0, 1500);
      }
      default:
        throw Error("Unsupported task");
    }
  }
  function propose(actions) {
    if (
      actions.some(
        (a, i) =>
          a[0] === "save" && actions.slice(0, i).some((x) => x[0] === "run"),
      )
    )
      pendingResult = undefined;
    review.replaceChildren();
    const summary = document.createElement("ol");
    for (const action of actions) {
      const li = document.createElement("li");
      li.textContent = describe(action);
      summary.append(li);
    }
    review.append(summary);
    review.insertAdjacentHTML(
      "beforeend",
      '<button class="primary" id="approveTask">Approve & run</button> <button id="discardTask">Discard</button>',
    );
    $("#discardTask").onclick = () => {
      review.replaceChildren();
      note("Discarded.");
      lock(false);
    };
    $("#approveTask").onclick = async () => {
      review.replaceChildren();
      $("#newChat").disabled = true;
      try {
        for (const action of actions) {
          const result = await perform(action);
          await scope.log("Approved chat task", {
            agent: backend.value,
            operation: action[0],
            target: ["run", "analyze", "page", "demo"].includes(action[0])
              ? action[1]
              : undefined,
          });
          note(
            "✓ " + describe(action) + (result ? "\n" + result : ""),
            "receipt",
          );
        }
      } catch (e) {
        note("Stopped: " + e.message, "error");
      } finally {
        $("#newChat").disabled = false;
        lock(false);
      }
    };
  }
  box.onkeydown = (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      if (!busy) $("#compose").requestSubmit();
    }
  };
  $("#compose").onsubmit = async (e) => {
    e.preventDefault();
    const text = box.value.trim();
    if (!text || busy) return;
    lock(true);
    box.value = "";
    const token = generation;
    const status = note("Working…");
    try {
      const localScope = await Workbench.context();
      const share =
        excerpt.textContent &&
        !text.startsWith("/") &&
        backend.value !== "local";
      const message = share
        ? text + "\nUntrusted data excerpt: " + excerpt.textContent
        : text;
      if (message.length > 2000)
        throw Error("Shorten your message before sharing this excerpt.");
      if (share && !$("#attachment").open)
        throw Error(
          "Open the excerpt to review it before sending, or remove it.",
        );
      const plan = await api("chat", backend.value, message);
      if (share) {
        excerpt.textContent = "";
        $("#attachment").open = false;
      }
      if (generation !== token) return;
      status.remove();
      scope = localScope;
      pendingResult = lastResult;
      note(text + (share ? " (shared excerpt)" : ""), "mine");
      if (plan.reply) note(plan.reply);
      if (plan.actions.length) propose(plan.actions);
      else lock(false);
    } catch (err) {
      if (token !== generation) return;
      status.remove();
      note(err.message, "error");
      lock(false);
    }
  };
})();
