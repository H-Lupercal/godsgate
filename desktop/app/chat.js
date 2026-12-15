(() => {
  const panel = $("#chatPanel"),
    backend = $("#chatBackend"),
    log = $("#chatLog"),
    review = $("#taskReview"),
    box = $("#message"),
    send = $("#sendChat");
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
        : "Ask me to find tools, run lookups or organize favorites. Results stay in Fieldkit.",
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
    if (op === "configure") return `Use Ollama model ${arg} at 127.0.0.1:${n}`;
    if (op === "website")
      return `Open browser: ${n} · ${new URL(tool(n).url).hostname}`;
    if (op === "run")
      return `Send “${arg}” to ${act(n)[0] === "Loopback" ? "local Ollama" : act(n)[0]} via ${n}${state.keys.includes(n) ? " (uses saved key; fees may apply)" : ""}`;
    if (op === "export")
      return "Save the last displayed result via file picker";
    return `${op[0].toUpperCase() + op.slice(1)}: ${n}`;
  }
  async function perform([op, n, arg]) {
    switch (op) {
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
        lastResult = { tool: n, results: value };
        return JSON.stringify(value, null, 2).slice(0, 1500);
      }
      default:
        throw Error("Unsupported task");
    }
  }
  function propose(actions) {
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
      const plan = await api("chat", backend.value, text);
      if (generation !== token) return;
      status.remove();
      note(text, "mine");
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
