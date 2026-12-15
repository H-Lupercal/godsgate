const $ = (s) => document.querySelector(s),
  api = window.fieldkit;
const esc = (s) =>
  String(s).replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const paths = [
  "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z",
  "M5 3l15 9-15 9z",
  "M12 3l2.8 5.8L21 10l-4.5 4.5 1 6.2L12 18l-5.5 2.7 1-6.2L3 10l6.2-1.2Z",
  "M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v6l3 2",
  "M9 14l6-6M7 10l-3 3a5 5 0 0 0 7 7l3-3M17 14l3-3a5 5 0 0 0-7-7l-3 3",
  "M4 7h16v13H4zM12 3v4M8 12v2M16 12v2M9 17h6",
  "M8 3h5v10H8zM6 13h9M14 8a6 6 0 0 1 1 12H5M3 17h8",
  "M3 21 16 8M5 19Q1 4 21 3Q21 21 5 19",
  "M12 3a9 9 0 1 1-.1 0M10 9a3 3 0 1 1 0 6M16 16h1",
  "M8 3q-6 1-4 8t8 2 7 4-5 4M13 3q9 0 6 7t-9 7",
  "M6 3c0 10 12 8 12 18M18 3C18 13 6 11 6 21M7 6h10M7 18h10",
  "M5 4h14v16H5zM8 8h8M8 12h8M8 16h5",
  "M4 12h4l2-7 4 14 2-7h5",
  "M4 6h16v13H4zM8 6V3h8v3M4 12h16M11 11h2v3h-2z",
  "M3 18h18M6 15l4-6 4 5 3-4 3 5M16 4h2",
  "M4 5h16v12H9l-5 4zM8 10h8",
];
const icon = (i) =>
  `<svg aria-hidden="true" width="19" height="19" viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[i]}"/></svg>`;
let state,
  areas,
  section = "library",
  active = "Leaf mask",
  timer;
const tools = () => state.catalog,
  tool = (n) => tools().find((t) => t.name === n),
  has = (n) => state.prefs.favorites.includes(n),
  act = (n) => (Object.hasOwn(state.actions, n) ? state.actions[n] : null);
function toast(msg) {
  $("#notice").textContent = msg;
  $("#notice").hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => ($("#notice").hidden = true), 3700);
}
window.onunhandledrejection = (e) =>
  toast(e.reason.message || "Could not complete that request.");
const pages = {
  library: "Tool library",
  ready: "Run here",
  saved: "Favorites",
  history: "History",
  providers: "Providers",
  connections: "Connections",
  agent: "Agent setup",
};
async function refresh() {
  state = await api("state");
}
let provider;
async function show(id, select, organization) {
  provider = organization;
  await refresh();
  section = id;
  areas = [
    ...new Set(
      tools()
        .slice(2)
        .map((t) => t.area),
    ),
  ];
  const extraNav = Workbench.nav(id);
  const links = Object.keys(pages).map(
    (key, i) =>
      `<button data-section="${key}" class="${key === section ? "active" : ""}">${icon([0, 1, 2, 3, 13, 4, 5][i])}${pages[key]}</button>`,
  );
  $("#pages").innerHTML =
    extraNav + `<small>Catalog</small>` + links.slice(0, 5).join("");
  $("#settings").innerHTML = links.slice(5).join("");
  $("#version").textContent = `Fieldkit ${state.version}  ·  Local library`;
  document
    .querySelectorAll("[data-section]")
    .forEach((b) => (b.onclick = () => show(b.dataset.section)));
  const main = $("main");
  main.scrollTop = 0;
  if (Object.hasOwn(Workbench.pages, id))
    return Workbench.mount(main, id, select);
  if (id === "providers" && !provider) {
    main.innerHTML = `<div class="page"><h1>Providers</h1><p>Browse tools by organization or hosting platform. External resources open in your browser.</p><div class="providerGrid">${Object.entries(
      state.providers,
    )
      .map(([name, info]) => {
        const members = tools().filter((t) => t.providers?.includes(name));
        const integrated = members.filter((t) => act(t.name)).length;
        return `<button class="providerCard" data-provider="${esc(name)}"><small>${members.length} resources · ${integrated ? integrated + " in app" : "External"}</small><strong>${esc(name)} →</strong><span>${esc(info.summary)}</span></button>`;
      })
      .join("")}</div></div>`;
    main
      .querySelectorAll(".providerCard")
      .forEach(
        (button) =>
          (button.onclick = () =>
            show("providers", null, button.dataset.provider)),
      );
    return;
  }
  if (["library", "ready", "saved"].includes(id) || provider) {
    main.innerHTML = `<div class="library"><header><h1>${esc(provider || pages[id])}</h1><input type="search" id="search" aria-label="Search by name or task" placeholder="Search by name or task…  (Ctrl / ⌘ K)"></header><div class="bar"><select id="area" aria-label="Research area"><option value="">All fields</option>${areas.map((a) => `<option>${esc(a)}</option>`).join("")}</select><select id="mode" aria-label="Access"><option value="">All access</option><option>Offline</option><option>Ollama</option><option>Online API</option>${id === "ready" ? "" : "<option>External</option>"}</select><button id="ai" aria-pressed="false">AI only</button><small id="count"></small></div><div class="split"><div id="list"></div><aside aria-label="Tool details"></aside></div></div>`;
    if (provider) {
      const info = state.providers[provider];
      $("header").insertAdjacentHTML(
        "afterend",
        `<div class="providerInfo"><button id="allProviders">← Providers</button><p>${esc(info.account)}</p><button id="reference">${esc(info.reference)} ↗</button></div>`,
      );
      $("#allProviders").onclick = () => show("providers");
      $("#reference").onclick = () => api("external", info.reference);
    }
    if (select) active = select;
    $("#area").onchange =
      $("#mode").onchange =
      $("#search").oninput =
        () => list(true);
    $("#ai").onclick = (e) => {
      const on = e.currentTarget.getAttribute("aria-pressed") !== "true";
      e.currentTarget.setAttribute("aria-pressed", on);
      e.currentTarget.classList.toggle("primary", on);
      list(true);
    };
    list(true);
    return;
  }
  main.innerHTML = `<div class="page"><h1>${pages[id]}</h1><div id="body"></div></div>`;
  if (id === "connections") connections();
  if (id === "history") historyPage();
  if (id === "agent") agent();
}
function mode(n) {
  const a = act(n);
  return !a
    ? "External"
    : a[0] === "Loopback"
      ? "Ollama"
      : a[0] === "Offline"
        ? "Offline"
        : "Online API";
}
function list(reset = false) {
  const el = $("#list"),
    search = $("#search").value.toLowerCase().trim();
  const order = Object.keys(state.actions);
  const items = tools()
    .filter(
      (t) =>
        (!provider || t.providers?.includes(provider)) &&
        (section !== "ready" || act(t.name)) &&
        (section !== "saved" || has(t.name)) &&
        (!$("#area").value || $("#area").value === t.area) &&
        (!$("#mode").value || $("#mode").value === mode(t.name)) &&
        ($("#ai").getAttribute("aria-pressed") !== "true" ||
          t.kind !== "Companion") &&
        search
          .split(/\s+/)
          .every((q) =>
            [t.name, t.use, t.area, ...(t.providers || [])]
              .join(" ")
              .toLowerCase()
              .includes(q),
          ),
    )
    .sort(
      (a, b) =>
        (act(a.name) ? order.indexOf(a.name) : 100) -
          (act(b.name) ? order.indexOf(b.name) : 100) ||
        a.name.localeCompare(b.name),
    );
  if (!items.some((t) => t.name === active)) active = items[0]?.name;
  $("#count").textContent = items.length + " tools";
  const prev = el.scrollTop;
  el.innerHTML =
    items
      .map((t) => {
        const i = areas.indexOf(t.area);
        return `<div class="row ${active === t.name ? "current" : ""}"><button class="pick" data-name="${esc(t.name)}"><span class="symbol tone${i}">${icon(i + 6)}</span><span class="copy"><strong>${esc(t.name)}</strong><span>${esc(t.use)}</span></span><span class="tag ${act(t.name) ? "run" : ""}">${mode(t.name)}${act(t.name) ? "" : " ↗"}</span></button><button class="star" aria-label="Favorite ${esc(t.name)}" aria-pressed="${has(t.name)}">${icon(2)}</button></div>`;
      })
      .join("") ||
    '<div class="empty"><h3>No matching tools</h3><p>Clear filters or choose a star in the library to save a favorite.</p><button id="reset">All tools</button></div>';
  if ($("#reset"))
    $("#reset").onclick = () =>
      show(provider ? "providers" : "library", null, provider);
  el.querySelectorAll(".row").forEach((row) => {
    const b = row.querySelector(".pick"),
      n = b.dataset.name;
    b.onclick = () => {
      active = n;
      el.querySelector(".current")?.classList.remove("current");
      row.classList.add("current");
      detail();
    };
    row.querySelector(".star").onclick = async (e) => {
      const star = e.currentTarget;
      await api("favorite", n);
      await refresh();
      if (section === "saved") {
        list();
        return;
      }
      star.setAttribute("aria-pressed", has(n));
    };
  });
  el.scrollTop = reset ? 0 : prev;
  if (reset) el.querySelector(".current")?.scrollIntoView({ block: "nearest" });
  detail();
}
function detail() {
  const panel = $("aside"),
    t = tool(active);
  panel.scrollTop = 0;
  if (!t) {
    panel.innerHTML = "";
    return;
  }
  const n = t.name,
    a = act(n),
    photo = n === "Pl@ntNet API",
    off = mode(n) === "Offline",
    loop = n === "Ollama";
  const missing =
    (state.keys.includes(n) && !state.saved.includes(n)) ||
    (loop && !state.prefs.model);
  panel.innerHTML = `${off ? '<img class="art" src="herbarium.png" alt="">' : ""}<small class="eyebrow">${esc(t.area)}</small><h2>${esc(n)}</h2><small>${esc(t.kind)} · ${mode(n)}</small>${(t.providers || []).map((p) => `<button class="providerLink" data-org="${esc(p)}">${esc(p)} →</button>`).join("")}<p>${esc(loop ? "Ask a downloaded Ollama model to suggest tools in this library." : t.use)}</p>
 ${
   !a
     ? `<div class="box"><h3>${t.access === "Local candidate" ? "Separate installation" : "Use the provider site"}</h3><p>Not bundled. Check the provider’s setup, license and account requirements. No research files are sent when opening this link.</p>${t.verified ? "" : '<p class="error">This destination was not verified during the catalog review.</p>'}</div>`
     : `<div class="box"><p class="hint">${off ? "Runs here without a network connection. Use a PNG or JPEG. The longest edge is limited to 1,200 pixels." : loop ? `Task and tool names go to 127.0.0.1:${state.prefs.port}. Use only a trusted local model.` : `${photo ? "Your resized image and key" : state.keys.includes(n) ? "Your query and key" : "Your query"} go to ${a[0]} when you submit. ${state.keys.includes(n) ? "Provider quotas and fees may apply." : "Public lookup, no key needed. Rate limits may apply."}`}</p>
 ${missing ? '<button id="connect" class="primary">Set up connection</button>' : off || photo ? '<label for="file">Choose a photo</label><input type="file" accept="image/png,image/jpeg" id="file"><div id="image"></div>' : `<label for="query">${esc(a[1])}</label><input id="query" class="wide" maxlength="300" placeholder="${esc(a[2])}"><div class="controls"><button class="primary" id="run">${loop ? "Suggest tools" : "Look up"}</button><button class="quiet" id="example">Use example</button></div>`}
 <div id="result" aria-live="polite"></div></div>`
 }
 <div class="box"><button id="site" class="quiet">${off ? "Project source" : a ? "Provider details" : t.access === "Local candidate" ? "Open project" : "Open website"} ↗</button><p class="hint">${esc(new URL(t.url).hostname)}</p></div>`;
  panel
    .querySelectorAll("[data-org]")
    .forEach((b) => (b.onclick = () => show("providers", n, b.dataset.org)));
  $("#site").onclick = () => api("external", n);
  if ($("#connect")) $("#connect").onclick = () => show("connections");
  if ($("#file")) $("#file").onchange = () => imageTool(n);
  if (off) {
    const demo = document.createElement("button");
    demo.id = "demo";
    demo.className = "quiet";
    demo.textContent = "Try the illustration above";
    $("#image").before(demo);
    demo.onclick = () => {
      $("#file").value = "";
      imageTool(n, true);
    };
  }
  if ($("#run")) {
    $("#example").onclick = () => {
      $("#query").value = a[2];
      $("#query").focus();
    };
    $("#query").onkeydown = (e) => {
      if (e.key === "Enter") $("#run").click();
    };
    $("#run").onclick = () => submit(n, $("#query").value);
  }
}
async function submit(n, q) {
  const out = $("#result"),
    b = $("#run");
  b.disabled = true;
  out.textContent = "Waiting for a response…";
  try {
    const value = await api("run", n, q);
    if (out.isConnected && b.isConnected) display(n, value);
    return value;
  } catch (e) {
    if (b.isConnected) out.textContent = e.message;
  } finally {
    b.disabled = false;
  }
}
let lastResult;
function display(n, data) {
  lastResult = { tool: n, results: data };
  const out = $("#result"),
    rows = Array.isArray(data) ? data : [data];
  out.innerHTML =
    "<h3>Results</h3>" +
    (!rows.length
      ? "<p>No matches returned.</p>"
      : rows
          .map(
            (row) =>
              "<dl>" +
              Object.entries(row)
                .filter(([, v]) => v != null)
                .map(
                  ([k, v]) =>
                    `<dt>${esc(k)}</dt><dd>${esc(Array.isArray(v) ? v.join(", ") : v)}</dd>`,
                )
                .join("") +
              "</dl>",
          )
          .join("")) +
    '<button id="export">Save JSON</button> <button id="addResult">Add to project</button>';
  $("#addResult").onclick = async () => {
    await Workbench.store({ tool: n, results: data });
    toast("Added to current project");
  };
  $("#export").onclick = async () => {
    if (await api("export", JSON.stringify({ tool: n, results: data })))
      toast("Saved results");
  };
  if (n === "Ollama")
    for (const name of data.tools) {
      const b = document.createElement("button");
      b.textContent = name;
      b.onclick = () => show("library", name);
      out.append(b);
    }
  if (n === "Specimen palette") {
    const strip = document.createElement("canvas");
    strip.width = 500;
    strip.height = 45;
    const ctx = strip.getContext("2d");
    let x = 0;
    for (const item of data) {
      ctx.fillStyle = item.color;
      ctx.fillRect(x, 0, item.percent * 5 + 1, 45);
      x += item.percent * 5;
    }
    out.prepend(strip);
  }
}
async function imageTool(n, demo = false) {
  const file = $("#file").files[0],
    box = $("#image");
  box.innerHTML = "";
  $("#result").innerHTML = "";
  if (!file && !demo) return;
  if (
    !demo &&
    (!["image/png", "image/jpeg"].includes(file.type) || file.size > 20000000)
  ) {
    toast("Choose a JPEG or PNG under 20 MB.");
    return;
  }
  let im;
  try {
    const source = demo ? $(".art") : file;
    if (demo) await source.decode();
    im = await createImageBitmap(source);
  } catch {
    toast("Could not decode the image.");
    return;
  }
  if (!box.isConnected || file !== $("#file").files[0]) {
    im.close();
    return;
  }
  const scale = Math.min(1, 1200 / Math.max(im.width, im.height));
  box.innerHTML = '<canvas id="photo"></canvas><div id="steps"></div>';
  const canvas = $("#photo"),
    steps = $("#steps");
  canvas.width = Math.max(1, Math.round(im.width * scale));
  canvas.height = Math.max(1, Math.round(im.height * scale));
  const c = canvas.getContext("2d");
  c.fillStyle = "white";
  c.fillRect(0, 0, canvas.width, canvas.height);
  c.drawImage(im, 0, 0, canvas.width, canvas.height);
  im.close();
  const raw = c.getImageData(0, 0, canvas.width, canvas.height);
  if (n === "Pl@ntNet API") {
    steps.innerHTML =
      '<p class="hint">This sends the visible photo to Pl@ntNet, not its original metadata. Check the image for identifying details.</p><button class="primary" id="run">Send photo to Pl@ntNet</button>';
    $("#run").onclick = () =>
      canvas.toBlob(
        async (blob) => {
          if (!blob) {
            toast("Cannot convert this photo.");
            return;
          }
          const buf = await blob.arrayBuffer();
          if (canvas.isConnected) submit(n, new Uint8Array(buf));
        },
        "image/jpeg",
        0.9,
      );
    return;
  }
  if (n === "Specimen palette") {
    display(n, palette(raw.data));
    await api("offline", n);
    return;
  }
  const samples = [[], []];
  steps.innerHTML =
    '<p id="guide"></p><div class="controls"><button id="classify" class="primary">Create mask</button><button id="resetImage">Reset</button></div><p class="hint">Nearest mean RGB classifier. The highlighted fraction includes all similar colors, not calibrated leaf area.</p>';
  const guide = () => {
    $("#guide").textContent =
      `Click a ${samples[0].length === samples[1].length ? "leaf" : "background"} pixel. Alternate for more samples. Leaf: ${samples[0].length} · Background: ${samples[1].length}`;
    $("#classify").disabled = !samples[1].length;
  };
  guide();
  $("#resetImage").onclick = () => {
    samples.forEach((s) => (s.length = 0));
    c.putImageData(raw, 0, 0);
    $("#result").innerHTML = "";
    guide();
  };
  canvas.onclick = (e) => {
    const rect = canvas.getBoundingClientRect(),
      x = Math.floor(((e.clientX - rect.left) * canvas.width) / rect.width),
      y = Math.floor(((e.clientY - rect.top) * canvas.height) / rect.height),
      i = 4 * (y * canvas.width + x),
      k = Number(samples[0].length !== samples[1].length);
    samples[k].push(raw.data.slice(i, i + 3));
    c.fillStyle = k ? "#e65017" : "#20b3ff";
    c.fillRect(x - 4, y - 4, 9, 9);
    guide();
  };
  $("#classify").onclick = () => {
    const bits = mask(raw.data, ...samples),
      colored = c.createImageData(canvas.width, canvas.height);
    let count = 0;
    for (let i = 0; i < bits.length; i++) {
      count += bits[i];
      const j = i * 4;
      for (let k = 0; k < 3; k++)
        colored.data[j + k] = bits[i]
          ? [113, 210, 134][k]
          : raw.data[j + k] * 0.28;
      colored.data[j + 3] = 255;
    }
    c.putImageData(colored, 0, 0);
    display(n, {
      width: canvas.width,
      height: canvas.height,
      classifiedPixels: count,
      percent: +((100 * count) / bits.length).toFixed(2),
    });
    api("offline", n);
  };
}
function connections() {
  const p = state.prefs;
  $("#body").innerHTML =
    `<p>Only connect what you use. No Fieldkit account is required.</p><div class="box"><h3>Chat agents</h3><p>Use your own CLI installation. Sign in through the CLI, not here. Only choose executables you trust.</p><div id="agents"></div><button id="rescan">Rescan</button></div><div class="box"><h3>Ollama · Local tool finder</h3><p>Choose a local model to suggest tools by task. Discovery only checks the selected loopback port. No downloads.</p><div class="controls"><label>Port<input type="number" id="port" min="1024" max="65535" required value="${Number(p.port)}"></label><button id="detect">Find models</button><button class="quiet" id="ollama">Get Ollama ↗</button></div><div id="models" class="controls"></div><p class="hint">${p.model ? "Configured: " + esc(p.model) + " on " + p.port : "No model selected"}</p></div>
 <div class="box"><h3>API keys</h3><p>${state.secure ? "Keys are encrypted locally with OS-backed storage." : "OS key storage is unavailable. Keys are kept in memory until you quit."} Saving does not validate a key. Try a request to check access. Never paste an account password.</p></div>` +
    state.keys
      .map(
        (n, i) =>
          `<div class="box"><div class="line"><h3>${esc(n)}</h3><span class="stamp">${state.saved.includes(n) ? "Key set" : state.stored.includes(n) ? "Locked" : "Not connected"}</span></div><p>${i ? "Search scholarly works by topic." : "Identify a plant from a photograph."} Check provider pricing and quotas.</p><label for="key${i}">${esc(n)} API key</label><div class="controls"><input id="key${i}" type="password" autocomplete="off" maxlength="1024"><button class="primary" id="save${i}">Save key</button><button id="remove${i}">Remove</button></div><div class="controls"><button class="quiet" id="account${i}">Provider account ↗</button><button id="try${i}">Open tool</button></div></div>`,
      )
      .join("");
  const agents = $("#agents");
  async function scan() {
    const entries = await api("cliStatus");
    if (!agents.isConnected) return;
    agents.innerHTML = entries
      .map(
        ({ id, manual, available, path }) =>
          `<div class="cliRow"><strong>${id === "codex" ? "Codex" : "Claude Code"}</strong> · ${available ? (manual ? "Selected" : "Detected") : "Not found"}<p class="hint">${esc(path || "Choose a local executable or install the CLI and rescan.")}</p><div class="controls"><button data-cli="${id}" data-mode="choose">Choose executable</button>${manual ? `<button data-cli="${id}" data-mode="auto">Use automatic detection</button>` : ""}</div></div>`,
      )
      .join("");
    agents.querySelectorAll("button").forEach(
      (b) =>
        (b.onclick = async () => {
          if (await api("selectCli", b.dataset.cli, b.dataset.mode))
            await scan();
        }),
    );
    window.dispatchEvent(
      new CustomEvent("cliRefresh", {
        detail: entries.filter((t) => t.available).map((t) => t.id),
      }),
    );
  }
  $("#rescan").onclick = scan;
  scan();
  $("#ollama").onclick = () => api("external", "Ollama");
  $("#port").oninput = () => $("#models").replaceChildren();
  $("#detect").onclick = async () => {
    if (!$("#port").reportValidity()) return;
    const port = Number($("#port").value),
      el = $("#models");
    el.textContent = "Looking for models…";
    const names = await api("models", port).catch((e) => {
      el.textContent = e.message;
      return null;
    });
    if (!names || !el.isConnected || port !== Number($("#port").value)) return;
    if (!names.length) {
      el.textContent = "No local models were found.";
      return;
    }
    el.innerHTML = `<select id="model" aria-label="Local model">${names.map((n) => `<option>${esc(n)}</option>`).join("")}</select><button class="primary" id="use">Use model</button>`;
    $("#use").onclick = async () => {
      await api("configure", port, $("#model").value);
      show("library", "Ollama");
    };
  };
  state.keys.forEach((n, i) => {
    $("#account" + i).onclick = () => api("account", n);
    $("#try" + i).onclick = () => show("library", n);
    $("#save" + i).onclick = async () => {
      const input = $("#key" + i);
      if (!input.value.trim()) return toast("Enter a key first.");
      await api("key", n, input.value.trim());
      input.value = "";
      toast("Key set");
      show(section);
    };
    $("#remove" + i).onclick = async () => {
      await api("key", n, "");
      toast("Key removed");
      show(section);
    };
  });
}
function agent() {
  $("#body").innerHTML =
    `<p>Let an MCP-compatible agent search the catalog and prepare a tool selection and local model settings. Only you can apply them. The bridge offers no shell, installs, keys or research data.</p><div class="box"><h3>Local MCP bridge</h3><p>Off by default. Use a trusted client. Disabling clears pending changes.</p><button id="enable" class="primary">${state.agent ? "Disable" : "Enable"} agent setup</button></div>` +
    (state.agent
      ? `<div class="box"><h3>1. Connect your agent</h3><p>Merge this server entry into your client’s stdio MCP configuration, then restart the client. Keep your existing server entries.</p><pre>${esc(state.config)}</pre><button id="copy">Copy configuration</button></div><div class="box"><h3>2. Ask your agent</h3><p>Try: “Use Fieldkit to prepare a plant photography workspace. Favorite Leaf mask, Specimen palette and GBIF. Leave my model settings alone.”</p></div><div class="box"><h3>3. Review proposed changes</h3><div class="controls"><button id="refresh">Refresh</button></div>${state.plan ? `<p>Add favorites: ${esc(state.plan.favorites.join(", ") || "none")}<br>Ollama: ${state.plan.port ? `port ${state.plan.port}, model ${esc(state.plan.model || "not set")}` : "unchanged"}</p><button id="apply" class="primary">Apply setup</button> <button id="reject">Discard</button>` : "<p>No pending setup. Refresh after your agent submits a proposal.</p>"}</div>`
      : "");
  $("#enable").onclick = async () => {
    await api("enable", !state.agent);
    show(section);
  };
  if (state.agent) {
    $("#copy").onclick = async () => {
      await api("copy");
      toast("Configuration copied");
    };
    $("#refresh").onclick = () => show(section);
    if (state.plan)
      for (const id of ["apply", "reject"])
        $("#" + id).onclick = async () => {
          await api("review", state.plan, id === "apply");
          toast(id === "apply" ? "Setup applied" : "Proposal discarded");
          show(section);
        };
  }
}
function historyPage() {
  const p = state.prefs;
  $("#body").innerHTML =
    `<p>Only tool names and times are kept, up to 75 visits. No queries, results or photos.</p><div class="controls"><label><input id="record" type="checkbox" ${p.record ? "checked" : ""}>Keep local history</label><button id="clear">Clear history</button></div>` +
    (p.history.length
      ? p.history
          .map(
            (h) =>
              `<div class="history"><button class="quiet">${esc(h.name)}</button><span>${esc(new Date(h.time).toLocaleString())}</span></div>`,
          )
          .join("")
      : "<p>No activity yet. Run a tool or open a website from the library.</p>");
  $("#record").onchange = (e) => api("record", e.target.checked);
  $("#clear").onclick = async () => {
    await api("clear");
    show(section);
  };
  document
    .querySelectorAll(".history button")
    .forEach((b) => (b.onclick = () => show("library", b.textContent)));
}
document.addEventListener("keydown", async (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    if (!$("#search")) await show("library");
    $("#search").select();
  }
});
show("library");
