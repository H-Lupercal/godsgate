window.dyohelixPages = {};
for (const [key, path, setup] of [
  [
    "pdfReady",
    "./vendor/pdf.mjs",
    async (lib) => {
      lib.GlobalWorkerOptions.workerSrc = new URL(
        "./vendor/pdf.worker.mjs",
        location.href,
      ).href;
      window.pdfjsLib = lib;
    },
  ],
  [
    "h5Ready",
    "./vendor/h5/hdf5_hl.js",
    async (lib) => {
      window.h5wasm = lib;
      await lib.ready;
    },
  ],
]) {
  let promise;
  Object.defineProperty(window, key, {
    get() {
      return (promise ??= import(path).then(async (lib) => {
        await setup(lib);
        return lib;
      }));
    },
  });
}
const Workbench = (() => {
  const pages = {
    projects: "Projects",
    discover: "Find a tool",
    viewers: "File viewer",
    charts: "Charts",
    flows: "Workflows",
    papers: "Literature",
    models: "Local models",
    apps: "Applications",
    extensions: "Extensions",
  };
  const nav = (id) =>
    Object.entries(pages)
      .map(
        ([key, label], i) =>
          `<button data-section="${key}" class="${key === id ? "active" : ""}">${icon([13, 6, 11, 14, 4, 11, 12, 0, 5][i])}${label}</button>`,
      )
      .join("");
  const call = (op, ...args) =>
    window.dyohelix("module", "projects", [op, ...args]);
  let current,
    selected,
    epoch = 0;
  async function context(page = "projects") {
    const list = await call("list");
    current ??= localStorage.getItem("dyohelix.active");
    if (!list.some((p) => p.id === current)) current = list[0].id;
    const id = current;
    const project = await call("get", id);
    const fresh = async () => Object.assign(project, await call("get", id));
    const read = (fid) => call("read", id, fid);
    const text = async (fid) => new TextDecoder().decode(await read(fid));
    async function table(fid) {
      const item = project.files.find((f) => f.id === fid);
      if (!item) throw Error("Choose a table.");
      let rows;
      if (item.kind === "xlsx") {
        const bytes = await read(fid);
        let total = 0;
        fflate.unzipSync(bytes, {
          filter: (f) => {
            total += f.originalSize;
            if (total > 64 * 1024 * 1024)
              throw Error("Workbook expands beyond 64 MiB");
            return false;
          },
        });
        const [head, ...data] = await readSheet(bytes, 1);
        if (!head || new Set(head.map(String)).size !== head.length)
          throw Error("A unique header row is required.");
        rows = data.map((row) =>
          Object.fromEntries(head.map((x, i) => [x, String(row[i] ?? "")])),
        );
      } else if (item.kind === "json") {
        rows = JSON.parse(await text(fid));
        if (
          !Array.isArray(rows) ||
          rows.some((r) => !r || typeof r !== "object" || Array.isArray(r))
        )
          throw Error("Expected a JSON array of records.");
      } else {
        const parsed = Papa.parse(await text(fid), {
          header: true,
          skipEmptyLines: "greedy",
          delimiter: item.kind === "tsv" ? "\t" : ",",
          preview: 100001,
        });
        if (parsed.errors.length)
          throw Error("Check the delimiter, quoting and number of columns.");
        rows = parsed.data;
      }
      if (rows.length > 100000)
        throw Error("Split tables larger than 100,000 rows.");
      return rows;
    }
    const kit = {
      project,
      list,
      file: project.files.find((f) => f.id === selected) || null,
      catalog: state.catalog,
      actions: state.actions,
      providers: state.providers,
      read,
      text,
      table,
      csv: (rows) => Papa.unparse(rows, { escapeFormulae: true }),
      notice: toast,
      open: async (n) => {
        if (tool(n)) return show("library", n);
        const result = await api("module", "extensions", ["open", n]);
        if (result?.error) toast(result.error);
      },
      go: (p, f) => show(p, f),
      lookup: (n, q) => api("run", n, q),
      call: (op, ...args) => api("module", page, [op, ...args]),
      tools: () => api("module", "extensions", ["list"]),
      save: async (label, bytes, details = {}) => {
        const f = await call("save", id, label, bytes, { page, ...details });
        await fresh();
        return f;
      },
      log: async (action, details = {}) => {
        await call("log", id, action, details);
        await fresh();
      },
      choose: async () => {
        const files = await call("choose", id);
        await fresh();
        return files;
      },
      export: (name, data) => call("export", id, name, data),
    };
    return kit;
  }
  function switchTo(id) {
    if ($("#newChat").disabled) {
      $("#projectChoice").value = current;
      return toast("Finish the approved task before switching projects.");
    }
    current = id;
    selected = null;
    localStorage.setItem("dyohelix.active", id);
    lastResult = null;
    $("#newChat").click();
    return show("projects");
  }
  async function mount(main, page, file) {
    const seq = ++epoch;
    if (file) selected = file;
    main.innerHTML = '<p class="fk-loading">Opening workspace…</p>';
    const kit = await context(page);
    if (seq !== epoch || section !== page) return;
    main.innerHTML = `<header class="fk-head"><div><small>Local workspace</small><h1>${pages[page]}</h1></div><select aria-label="Active project" id="projectChoice">${kit.list.map((p) => `<option value="${esc(p.id)}" ${p.id === current ? "selected" : ""}>${esc(p.name)}</option>`).join("")}</select></header><div class="fk-page fk-${page}"></div>`;
    $("#projectChoice").onchange = (e) => switchTo(e.target.value);
    const root = main.querySelector(".fk-page");
    try {
      await window.dyohelixPages[page](root, kit);
    } catch (e) {
      root.textContent = "Could not open this view. " + e.message;
      throw e;
    }
  }
  async function store(value) {
    if (!value) throw Error("Run a tool first.");
    const k = await context();
    const f = await k.save(
      value.tool.replace(/[^a-z0-9 _-]/gi, "") + ".json",
      JSON.stringify(value.results, null, 2),
      { tool: value.tool, source: act(value.tool)?.[0] },
    );
    selected = f.id;
    return f;
  }
  window.dyohelixPages.projects = async (root, k) => {
    const p = k.project,
      items = [...p.files].reverse();
    root.innerHTML = `<div class="fk-strip"><div><small>On this device</small><h2>${esc(p.name)}</h2><span>${items.length} files · ${p.events.length} records</span></div><div class="controls"><button id="importFiles" class="primary">Import files</button><button id="restoreProject">Restore bundle</button></div></div>
 <form class="controls" id="createProject"><input aria-label="New project name" placeholder="New project name" maxlength="96" required><button>New project</button></form>
 <p>Drop files here, or use Import files. Copies stay in the project and are not uploaded. Up to 32 MiB each. Only import data you trust. Local projects are not encrypted.</p>
 ${items.length ? `<div class="controls"><input type="search" placeholder="Filter files" aria-label="Filter files" id="filterFiles"><button id="allFiles">Select visible</button><button id="bundle">Export selection</button><label><input type="checkbox" id="includeLog"> Include full activity</label></div><p class="hint">Bundles include selected files and checksums (32 MiB total). Inspect files and activity for sensitive data before sharing. Checksums verify contents, not authorship.</p>` : '<div class="box"><h3>Start with a table or an image</h3><p>Import a spreadsheet to make charts, open a PDF or explore a local workflow. You can also save results from the tool library here.</p><button id="sampleTable">Try a sample table</button></div>'}
 <div id="fileShelf"></div><details class="box"><summary>Activity and checksums</summary><p>Last 1,000 events, newest first. Imported records are supplied by the bundle author.</p>${[
   ...p.events,
 ]
   .reverse()
   .map(
     (e) =>
       `<details><summary>${esc(e.action)} · ${esc(new Date(e.time).toLocaleString())} · ${esc(e.version)}</summary><pre>${esc(JSON.stringify(e.details, null, 2))}</pre></details>`,
   )
   .join("")}</details>`;
    root.ondragover = (e) => {
      e.preventDefault();
      root.classList.add("dragging");
    };
    root.ondragleave = () => root.classList.remove("dragging");
    root.ondrop = async (e) => {
      e.preventDefault();
      root.classList.remove("dragging");
      const files = [...e.dataTransfer.files];
      if (
        !files.length ||
        files.length > 300 ||
        files.some((f) => f.size > 32 * 1024 * 1024) ||
        files.reduce((n, f) => n + f.size, 0) > 256 * 1024 * 1024
      )
        return toast("Drop up to 300 files, 32 MiB each, 256 MiB total.");
      let first;
      try {
        for (const f of files) {
          const item = await k.save(
            f.name,
            new Uint8Array(await f.arrayBuffer()),
            { source: "Dropped file" },
          );
          first ??= item.id;
        }
      } finally {
        if (root.isConnected && first) await show("projects", first);
      }
    };
    const q = (s) => root.querySelector(s);
    q("#createProject").onsubmit = async (e) => {
      e.preventDefault();
      const value = q("#createProject input").value.trim();
      if (!value || k.list.some((x) => x.name === value))
        return toast("Enter a unique project name.");
      await switchTo((await call("create", value)).id);
    };
    q("#importFiles").onclick = async () => {
      const files = await k.choose();
      if (files.length && root.isConnected) await show("projects", files[0].id);
    };
    q("#restoreProject").onclick = async () => {
      const restored = await call("restore");
      if (restored) await switchTo(restored.id);
    };
    if (!items.length) {
      q("#sampleTable").onclick = async () => {
        const f = await k.save(
          "Example plots.csv",
          "plot,height_cm,leaves,id,lat,lon\nA,16,4,a,40,-120\nB,23,7,b,39,-119\nC,14,3,c,38,-121\nD,22,6,d,39,-120\nE,31,8,e,38,-119\nF,19,4,f,40,-119",
          { source: "Illustrative sample, not observations" },
        );
        await show("projects", f.id);
      };
      return;
    }
    const shelf = q("#fileShelf");
    shelf.innerHTML = items
      .map(
        (f, i) =>
          `<article class="fk-file ${f.id === selected ? "fk-current" : ""}" data-i="${i}"><input type="checkbox" aria-label="Include ${esc(f.name)}"><div><strong>${esc(f.name)}</strong><p>${esc(f.kind)} · ${f.size.toLocaleString()} bytes · ${esc(new Date(f.created).toLocaleString())}</p></div><div class="controls"><button data-to="viewers">View</button>${["csv", "tsv", "xlsx", "json"].includes(f.kind) ? '<button data-to="charts">Plot</button><button data-to="flows">Workflow</button>' : ""}<button data-to="discover">Tools</button><button data-to="save">Save as</button></div></article>`,
      )
      .join("");
    shelf.onclick = async (e) => {
      const to = e.target.dataset.to;
      if (!to) return;
      const f = items[e.target.closest("article").dataset.i];
      if (to === "save") return k.export(f.name, await k.read(f.id));
      return show(to, f.id);
    };
    q("#filterFiles").oninput = (e) => {
      for (const row of shelf.children)
        row.hidden = !items[row.dataset.i].name
          .toLowerCase()
          .includes(e.target.value.toLowerCase());
    };
    q("#allFiles").onclick = () => {
      for (const row of shelf.children)
        row.querySelector("input").checked = !row.hidden;
    };
    q("#bundle").onclick = async () => {
      const ids = [...shelf.querySelectorAll("input:checked")].map(
        (el) => items[el.closest("article").dataset.i].id,
      );
      if (!ids.length) return toast("Select files to include.");
      if (await call("bundle", p.id, ids, q("#includeLog").checked))
        toast("Project bundle saved.");
    };
  };
  return {
    context,
    nav,
    mount,
    pages,
    store,
    get selection() {
      return selected;
    },
  };
})();
