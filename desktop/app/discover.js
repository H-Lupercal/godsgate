(() => {
  "use strict";
  const aliases = new Map();
  for (const group of [
    "photo image photos images picture pictures photograph photographs jpeg jpg png",
    "leaf leaves foliage",
    "plant plants flower flowers botanical",
    "color colors colour colours",
    "identify identification recognize id",
    "mask segment segmentation isolate separate outline",
    "map maps plot mapping",
    "observation observations sightings sighting",
    "bird birds birdsong",
    "sound audio song singing call calls recording recordings wav mp3",
    "name names",
    "taxon taxa taxonomy taxonomic",
    "paper papers article articles publications literature scholarly works",
    "pdf pdfs",
    "reference references citation citations bibliography",
    "table tables spreadsheet spreadsheets csv tsv xlsx",
    "tree trees phylogeny phylogenetic",
    "measure measuring measurement measurements",
    "chart graph charts visualize visualise",
  ]) {
    const words = group.split(" ");
    for (const word of words) aliases.set(word, words[0]);
  }
  const stop = new Set(
    "a an and are at by can do for from help how i in is it me my of on or please the this to tool tools use want what which with you need find search show looking best recommend".split(
      " ",
    ),
  );
  const normalize = (value) =>
    String(value ?? "")
      .slice(0, 1000)
      .toLowerCase()
      .normalize("NFKD")
      .replace(/\p{M}/gu, "")
      .replace(/@/g, "a")
      .replace(/[^\p{L}\p{N}]+/gu, " ")
      .trim();
  const terms = (text) =>
    new Set(
      text
        .split(" ")
        .filter((w) => w && !stop.has(w))
        .map((w) => aliases.get(w) || w),
    );

  // Each group is required; alternatives within a group are interchangeable.
  const tasks = [
    [
      "Leaf area",
      "leaf plant|measure area size",
      "ImageJ",
      "PlantCV",
      "LeafMachine3",
    ],
    [
      "Leaf outline",
      "leaf plant|mask background pixels",
      "Leaf mask",
      "PlantCV",
    ],
    [
      "Photo colors",
      "color|photo specimen dominant palette leaf",
      "Specimen palette",
      "ImageJ",
    ],
    [
      "Plant identification",
      "plant leaf|identify species",
      "Pl@ntNet Identify",
      "Pl@ntNet API",
      "iNaturalist",
    ],
    [
      "Field mapping",
      "map|observation field gps coordinates species",
      "QGIS",
      "eBird",
    ],
    [
      "Bird sounds",
      "bird|sound",
      "BirdNET Analyzer",
      "Merlin Bird ID",
      "OpenSoundscape",
    ],
    [
      "Name lookup",
      "scientific taxon species|name status synonym synonyms",
      "GBIF",
      "Catalogue of Life",
      "iNaturalist API",
    ],
    [
      "Paper search",
      "paper|topic about keywords keyword",
      "OpenAlex",
      "Semantic Scholar",
      "Europe PMC",
    ],
    ["DOI metadata", "doi", "Crossref", "OpenAlex"],
    ["PDF tables", "pdf|table", "Docling"],
    ["PDF references", "pdf|reference", "GROBID", "Zotero"],
    ["Reference management", "organize manage|paper reference pdf", "Zotero"],
    [
      "Data visualization",
      "chart|table data",
      "Orange Data Mining",
      "JupyterLab",
    ],
    [
      "Tree display",
      "tree|view display render chart newick",
      "FigTree",
      "iTOL",
    ],
  ];
  const profiles = [
    ["pdf", "PDF", "Extract tables from a PDF", "Docling", "GROBID", "Zotero"],
    [
      "jpg jpeg png webp image photo bmp",
      "Photo",
      "Dominant colors in a photo",
      "Specimen palette",
      "ImageJ",
      "Leaf mask",
    ],
    [
      "tif tiff",
      "TIFF",
      "Inspect scientific images",
      "Fiji",
      "ImageJ",
      "napari",
    ],
    [
      "csv tsv xlsx table spreadsheet json",
      "Table",
      "Chart spreadsheet data",
      "Orange Data Mining",
      "JupyterLab",
      "Morpheus",
    ],
    [
      "wav mp3 ogg flac audio m4a",
      "Audio",
      "Recognize bird calls",
      "BirdNET Analyzer",
      "OpenSoundscape",
      "Merlin Bird ID",
    ],
    [
      "nwk newick tree tre",
      "Tree",
      "View a phylogenetic tree",
      "FigTree",
      "iTOL",
      "Dendroscope 3",
    ],
    ["geojson kml gpx", "Geography", "Map field observations", "QGIS"],
    ["bib ris", "References", "Organize references", "Zotero"],
  ];
  function profile(file) {
    for (const key of [file?.name?.split(".").pop(), file?.kind]) {
      const row = profiles.find(([extensions]) =>
        extensions.split(" ").includes(key?.toLowerCase()),
      );
      if (row) {
        const [, label, example, ...names] = row;
        return { label, example, names };
      }
    }
    return null;
  }
  function index(catalog) {
    const seen = new Set();
    const entries = [];
    for (const tool of Array.isArray(catalog) ? catalog.slice(0, 5000) : []) {
      if (
        typeof tool?.name !== "string" ||
        !tool.name.trim() ||
        seen.has(tool.name)
      )
        continue;
      seen.add(tool.name);
      const name = normalize(tool.name);
      const providers = Array.isArray(tool.providers)
        ? tool.providers.slice(0, 12).join(" ")
        : "";
      entries.push({
        tool,
        name,
        title: terms(name),
        use: terms(normalize(tool.use)),
        provider: terms(normalize(providers)),
        meta: terms(normalize([tool.area, tool.kind, tool.access].join(" "))),
      });
    }
    return entries;
  }
  function score(query, entries, file) {
    const text = normalize(String(query ?? "").slice(0, 300));
    const tokens = terms(text);
    const offline = tokens.delete("offline");
    const words = [...tokens].slice(0, 32);
    const intents = tasks.filter(([, pattern]) =>
      pattern
        .split("|")
        .every((group) => group.split(" ").some((w) => words.includes(w))),
    );
    if (words.length === 1 && words[0] === "paper")
      intents.push([
        "Paper search",
        "",
        "OpenAlex",
        "Semantic Scholar",
        "Europe PMC",
      ]);
    if (words.length === 1 && words[0] === "reference")
      intents.push(["Reference management", "", "Zotero", "GROBID"]);
    const results = [];
    for (const { tool, name, title, use, provider, meta } of entries) {
      if (offline && tool.access !== "Built in") continue;
      const why = [];
      let points = 0;
      if (offline && !words.length) {
        points = 1;
        why.push("Built in");
      }
      if (text && name === text) {
        points = 10000;
        why.push("Exact name");
      } else if (text.length >= 3 && name.startsWith(text)) {
        points = 22;
        why.push("Name prefix");
      }
      for (const [label, , ...names] of intents) {
        const i = names.indexOf(tool.name);
        if (i >= 0) {
          points += 100 - 20 * i;
          why.push(label);
        }
      }
      const preferred = points > 0;
      let hits = 0;
      for (const word of words) {
        const weight = title.has(word)
          ? 10
          : provider.has(word)
            ? 9
            : use.has(word)
              ? 7
              : meta.has(word)
                ? 2
                : 0;
        if (weight) {
          points += weight;
          why.push(word);
          hits++;
        }
      }
      if (intents.length && !preferred && hits < Math.min(2, words.length))
        continue;
      // File context breaks ties, but never rescues a query with no evidence.
      if (text && !points) continue;
      const i = file?.names.indexOf(tool.name) ?? -1;
      if (i >= 0) {
        points += 4 - i;
        why.unshift(`${file.label} suggestion`);
      }
      if (points)
        results.push({ tool, points, why: why.slice(0, 4).join(" · ") });
    }
    return results.sort((a, b) => b.points - a.points);
  }
  function matches(query, catalog, file) {
    return score(query, index(catalog), file);
  }
  function rank(query, catalog) {
    return matches(query, catalog).map((row) => row.tool);
  }

  function node(tag, text, cls) {
    const el = document.createElement(tag);
    if (text) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  }
  function button(label, click, cls) {
    const el = node("button", label, cls);
    el.type = "button";
    el.addEventListener("click", click);
    return el;
  }
  async function discover(root, kit) {
    const page = node("div", null, "discovery");
    root.append(page);
    const extensions = await kit.tools();
    if (!page.isConnected) return;
    const entries = index([...kit.catalog, ...extensions]);
    const file = profile(kit.file);
    const selected = new Set();
    const input = node("input");
    input.type = "search";
    input.maxLength = 300;
    input.placeholder = "Describe a task, tool or provider";
    input.setAttribute("aria-label", "Find tools by task");
    const search = node("div", null, "controls");
    search.append(
      input,
      button("Clear", () => {
        input.value = "";
        refresh();
        input.focus();
      }),
    );
    const examples = node("div", null, "controls examples");
    for (const example of new Set(
      [
        file?.example,
        "Measure leaf area",
        "Map sightings",
        "Find papers by topic",
        "Identify a plant",
      ].filter(Boolean),
    )) {
      examples.append(
        button(example, () => {
          input.value = example;
          refresh();
          input.focus();
        }),
      );
    }
    page.append(node("h2", "What do you need to do?"), search, examples);
    const useFile = node("input");
    useFile.type = "checkbox";
    useFile.checked = !!file;
    if (kit.file) {
      const bar = node("div", null, "controls");
      if (file) {
        const label = node("label");
        label.append(useFile, `Suggest for ${kit.file.name} (${file.label})`);
        bar.append(label);
      } else
        bar.append(
          node(
            "span",
            `No format hints for ${kit.file.name}. Describe your task instead.`,
            "hint",
          ),
        );
      if (file?.label === "Table")
        bar.append(
          button("Chart locally", () => kit.go("charts", kit.file.id)),
        );
      bar.append(button("View file", () => kit.go("viewers", kit.file.id)));
      page.append(bar);
    }
    const help = node("details");
    help.append(
      node("summary", "How to choose a tool"),
      node(
        "p",
        "Start with a verb and a subject, such as “map sightings”. Add “offline” to restrict matches to built-in tools. Matches use catalog descriptions, provider names, synonyms and common tasks. File hints use the extension or type, not file contents. They suggest a topic, not guaranteed format support.",
      ),
      node(
        "p",
        "Compare up to three tools across searches. Open details to check inputs and setup. Local candidates may need installation. External sites and APIs may require accounts, fees or data sharing. Check terms before sending anything.",
      ),
    );
    const comparison = node("div", null, "comparison");
    const count = node("p", null, "hint");
    count.setAttribute("role", "status");
    const list = node("div", null, "suggested-tools");
    const more = button("Show more", () => {
      limit += 9;
      render();
    });
    page.append(
      node(
        "p",
        "Matching runs offline. No files are read or uploaded.",
        "hint",
      ),
      help,
      comparison,
      count,
      list,
      more,
    );
    let limit, results;
    const open = (tool) => button("Open details", () => kit.open(tool.name));
    function access(tool) {
      const action = Object.hasOwn(kit.actions, tool.name)
        ? kit.actions[tool.name]
        : null;
      if (action)
        return `${action[0] === "Offline" ? "Built in · offline" : action[0] === "Loopback" ? "Local model" : "Online · " + action[0]} · ${action[1]}`;
      return `${tool.access || "Extension"} · reference only`;
    }
    function compare() {
      comparison.replaceChildren();
      if (!selected.size) return;
      const table = node("table");
      table.append(
        node("caption", `Compare tools · ${selected.size} of 3 selected`),
      );
      for (const [label, field] of [
        ["Tool", (t) => t.name],
        ["Best for", (t) => t.use],
        ["Access & input", access],
        ["Area", (t) => t.area],
        ["Provider", (t) => t.providers?.join(", ")],
        ["Details", open],
        [
          "Selection",
          (t) =>
            button("Remove", () => {
              selected.delete(t);
              render();
            }),
        ],
      ]) {
        const row = node("tr");
        const heading = node("th", label);
        heading.scope = "row";
        row.append(heading);
        for (const tool of selected) {
          const cell = node(label === "Tool" ? "th" : "td");
          cell.append(field(tool) || "Not listed");
          row.append(cell);
        }
        table.append(row);
      }
      comparison.append(table);
    }
    function render() {
      compare();
      list.replaceChildren();
      count.textContent = results.length
        ? `${Math.min(limit, results.length)} of ${results.length} matches · strongest first`
        : input.value.trim()
          ? "No matches. Try a shorter task or check the tool name."
          : "Choose an example or type a task to start.";
      for (const { tool, why } of results.slice(0, limit)) {
        const card = node("article");
        const controls = node("div", null, "controls");
        const toggle = button(selected.has(tool) ? "Remove" : "Compare", () => {
          if (selected.has(tool)) selected.delete(tool);
          else selected.add(tool);
          render();
        });
        toggle.disabled = selected.size >= 3 && !selected.has(tool);
        toggle.setAttribute("aria-label", `${toggle.textContent} ${tool.name}`);
        controls.append(open(tool), toggle);
        card.append(
          node("h3", tool.name),
          node("div", tool.use),
          node("p", access(tool), "hint"),
          node("div", `Why: ${why}`, "hint"),
          controls,
        );
        list.append(card);
      }
      more.hidden = results.length <= limit;
    }
    function refresh() {
      limit = 9;
      results = score(input.value, entries, useFile.checked ? file : null);
      render();
    }
    input.addEventListener("input", refresh);
    useFile.addEventListener("change", refresh);
    refresh();
  }
  if (typeof window !== "undefined") {
    window.dyohelixRank = rank;
    window.dyohelixPages = window.dyohelixPages || {};
    window.dyohelixPages.discover = discover;
  }
  if (typeof module !== "undefined")
    module.exports = { rank, matches, profile, discover };
})();
