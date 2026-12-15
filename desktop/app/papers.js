(() => {
  "use strict";
  const text = (x, n = 1000) =>
    typeof x === "string"
      ? x
          .replace(/[\s\x00-\x1f]+/g, " ")
          .trim()
          .slice(0, n)
      : "";
  const maxRecords = 250;
  function record(r) {
    const title = text(r.title);
    if (!title) throw Error("Every reference needs a title.");
    const pmcid = text(r.pmcid).toUpperCase(),
      pmid = text(r.pmid);
    return {
      title,
      authors: Array.isArray(r.authors)
        ? r.authors
            .slice(0, 80)
            .map((x) => text(x, 160))
            .filter(Boolean)
        : [],
      year: text(r.year).match(/\d{4}/)?.[0] || "",
      journal: text(r.journal),
      doi: text(r.doi).replace(/^https?:\/\/(?:dx\.)?doi\.org\//i, ""),
      pmcid: /^PMC[1-9]\d{0,11}$/.test(pmcid) ? pmcid : "",
      pmid: /^\d{1,12}$/.test(pmid) ? pmid : "",
      abstract: text(r.abstract, 12000),
      abstractSource: r.abstract ? text(r.abstractSource || r.source, 100) : "",
      source: text(r.source, 100),
    };
  }
  function merge(existing, incoming) {
    const out = existing.slice();
    for (const item of incoming) {
      const r = record(item);
      const at = out.findIndex((x) =>
        x.doi && r.doi
          ? x.doi.toLowerCase() === r.doi.toLowerCase()
          : x.pmid && r.pmid
            ? x.pmid === r.pmid
            : x.pmcid && r.pmcid
              ? x.pmcid === r.pmcid
              : x.title.toLowerCase() === r.title.toLowerCase() &&
                x.year === r.year,
      );
      if (at < 0) out.push(r);
      else {
        const old = { ...out[at] };
        for (const k of Object.keys(r)) if (!old[k]?.length) old[k] = r[k];
        out[at] = old;
      }
      if (out.length > maxRecords)
        throw Error("Use smaller collections (250 references each).");
    }
    return out;
  }
  function risRows(input) {
    const rows = [];
    let fields, key;
    for (const line of input.split(/\r?\n/)) {
      const tag = line.match(/^([A-Z0-9]{2})\s*-\s*(.*)$/);
      if (tag?.[1] === "TY") {
        fields = Object.create(null);
        key = null;
        continue;
      }
      if (!fields) continue;
      if (tag?.[1] === "ER") {
        rows.push({
          title: fields.TI?.[0] || fields.T1?.[0],
          authors: fields.AU || fields.A1,
          year: fields.PY?.[0] || fields.Y1?.[0],
          journal: (fields.JF || fields.JO || fields.T2 || fields.JA)?.[0],
          abstract: (fields.AB || fields.N2)?.[0],
          doi: fields.DO?.[0],
          source: "RIS",
        });
        fields = null;
        if (rows.length > maxRecords) throw Error("Too many references.");
      } else if (tag) {
        key = tag[1];
        (fields[key] ??= []).push(tag[2]);
      } else if (key && line.trim())
        fields[key][fields[key].length - 1] += " " + line.trim();
    }
    return rows;
  }
  // Scan braced and quoted values rather than treating commas in titles as separators.
  function bibRows(input) {
    const entries = /@([a-z]+)\s*[{(]/gi,
      field = /[\s,]*([\w-]+)\s*=\s*/y;
    let m;
    const rows = [];
    while ((m = entries.exec(input))) {
      if (/^(comment|string|preamble)$/i.test(m[1])) continue;
      let i = input.indexOf(",", entries.lastIndex) + 1;
      if (!i) break;
      const f = Object.create(null);
      while (i < input.length) {
        field.lastIndex = i;
        const pair = field.exec(input);
        if (!pair) break;
        i = field.lastIndex;
        const open = input[i];
        let value = "";
        if (open === "{" || open === '"') {
          let depth = 0;
          i++;
          while (i < input.length) {
            const c = input[i++];
            if (c === "\\" && i < input.length) {
              value += input[i++];
              continue;
            }
            if (c === "{") {
              depth++;
              continue;
            }
            if (c === "}" && depth) {
              depth--;
              continue;
            }
            if (!depth && c === (open === "{" ? "}" : '"')) break;
            value += c;
          }
        } else {
          const start = i;
          while (i < input.length && !",})".includes(input[i])) i++;
          value = input.slice(start, i);
        }
        f[pair[1].toLowerCase()] = value;
      }
      entries.lastIndex = i;
      rows.push({
        title: f.title,
        authors: f.author?.split(/\band\b/i),
        journal: f.journal || f.journaltitle,
        doi: f.doi,
        year: f.year || f.date,
        abstract: f.abstract,
        pmid: f.pmid,
        pmcid: f.pmcid,
        source: "BibTeX",
      });
      if (rows.length > maxRecords) throw Error("Too many references.");
    }
    return rows;
  }
  function parse(input) {
    if (typeof input !== "string" || input.length > 4000000)
      throw Error("Import up to 4 million characters.");
    const rows = /^TY\s*-/m.test(input.trim())
      ? risRows(input.trim())
      : bibRows(input);
    if (!rows.length) throw Error("No RIS or BibTeX references found.");
    return merge([], rows);
  }
  function serialize(rows, format) {
    return (
      rows
        .map((item, i) => {
          const r = record(item);
          if (format === "ris")
            return [
              "TY  - JOUR",
              "TI  - " + r.title,
              ...r.authors.map((a) => "AU  - " + a),
              ...Object.entries({
                PY: r.year,
                JO: r.journal,
                DO: r.doi,
                AB: r.abstract,
              })
                .filter(([, v]) => v)
                .map(([k, v]) => `${k}  - ${v}`),
              "ER  - ",
            ].join("\r\n");
          const esc = (v) => v.replace(/[\\{}&%$#_]/g, (c) => "\\" + c);
          const fields = Object.entries({
            title: r.title,
            author: r.authors.join(" and "),
            year: r.year,
            journal: r.journal,
            doi: r.doi,
            pmid: r.pmid,
            pmcid: r.pmcid,
            abstract: r.abstract,
          })
            .filter(([, v]) => v)
            .map(([k, v]) => `  ${k} = {${esc(v)}}`);
          return `@article{dyohelix${i + 1},\n${fields.join(",\n")}\n}`;
        })
        .join("\n\n") + "\n"
    );
  }
  function passages(pages, term, source) {
    const hits = [],
      q = text(term, 160);
    if (!q) return hits;
    const pattern = new RegExp(q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "iu");
    for (const [i, page] of pages.entries()) {
      const at = page.search(pattern);
      if (at >= 0)
        hits.push({
          source,
          page: i + 1,
          quote: page.slice(Math.max(0, at - 140), at + q.length + 140),
        });
      if (hits.length >= 30) break;
    }
    return hits;
  }
  async function extractPDF(lib, data, active = () => true) {
    const task = lib.getDocument({
      data,
      isEvalSupported: false,
      disableFontFace: true,
    });
    const pages = [];
    let size = 0;
    try {
      const doc = await task.promise;
      for (let i = 1; i <= Math.min(doc.numPages, 100) && active(); i++) {
        const p = await doc.getPage(i);
        const content = await p.getTextContent();
        const str = text(content.items.map((x) => x.str).join(" "), 100000);
        size += str.length;
        if (size > 4000000)
          throw Error("Too much PDF text. Try a shorter document.");
        pages.push(str);
        p.cleanup?.();
      }
      return pages;
    } finally {
      await task.destroy();
    }
  }
  if (typeof module !== "undefined") {
    module.exports = { parse, serialize, merge, passages, extractPDF };
    return;
  }
  window.dyohelixPages = window.dyohelixPages || {};
  window.dyohelixPages.papers = async (root, kit) => {
    const panel = document.createElement("div");
    root.append(panel);
    const active = () => panel.isConnected;
    function add(parent, tag, content = "", cls = "") {
      const el = document.createElement(tag);
      el.className = cls;
      el.textContent = content;
      parent.append(el);
      return el;
    }
    const row = (p) => add(p, "div", "", "controls");
    const hint = (p, s) => add(p, "p", s, "hint");
    function input(p, label, max = 500) {
      const el = add(p, "input");
      el.placeholder = label;
      el.maxLength = max;
      el.setAttribute("aria-label", label);
      return el;
    }
    function select(p, label) {
      const el = add(p, "select");
      el.setAttribute("aria-label", label);
      return el;
    }
    function button(p, label, action, cls = "") {
      const b = add(p, "button", label, cls);
      b.type = "button";
      b.addEventListener("click", async () => {
        if (panel.inert) return;
        panel.inert = true;
        status.textContent = "Working…";
        try {
          const msg = await action();
          if (active()) status.textContent = msg || "Ready.";
        } catch (e) {
          if (active()) status.textContent = e.message || "Action failed.";
        } finally {
          panel.inert = false;
        }
      });
      return b;
    }
    let records = [],
      results = [];
    const checked = new Set();
    const status = hint(
      panel,
      "Local workspace · save a snapshot before leaving this page.",
    );
    status.setAttribute("role", "status");
    status.classList.add("paper-status");
    const local = add(panel, "div", "", "box");
    add(local, "h3", "Project collection");
    const files = row(local),
      sourceFile = select(files, "Project collection or citation file");
    const fileById = (el) => kit.project.files.find((x) => x.id === el.value);
    async function load(file, replace) {
      if (!file) return "Select a project file.";
      if (file.size > 12 * 1024 * 1024) throw Error("Citation file too large.");
      const data = await kit.text(file.id);
      if (!active()) return;
      let incoming;
      if (/\.json$/i.test(file.name)) {
        const snapshot = JSON.parse(data);
        if (
          !["dyohelix-papers-1", "fieldkit-papers-1"].includes(
            snapshot.format,
          ) ||
          !Array.isArray(snapshot.records) ||
          snapshot.records.length > maxRecords
        )
          throw Error("Not a dyohelix collection.");
        incoming = snapshot.records;
        if (replace) name.value = text(snapshot.name, 50);
      } else incoming = parse(data);
      records = merge(replace ? [] : records, incoming);
      checked.clear();
      render();
      return `${records.length} references · save a snapshot to keep changes.`;
    }
    button(files, "Open instead", () => load(fileById(sourceFile), true));
    button(files, "Merge", () => load(fileById(sourceFile), false));
    button(files, "Import RIS / BibTeX / PDF", async () => {
      const added = await kit.choose();
      if (!active()) return;
      refresh();
      const file = added?.find((f) => /\.(ris|bib|bibtex|pdf)$/i.test(f.name));
      if (!file) return "Choose a RIS, BibTeX or PDF file.";
      if (/\.pdf$/i.test(file.name)) {
        pdf.value = file.id;
        return "PDF added. Use passage search below.";
      }
      sourceFile.value = file.id;
      return load(file, false);
    });
    const saveRow = row(local),
      name = input(saveRow, "Collection name", 50);
    name.value = "Reading list";
    button(
      saveRow,
      "Save snapshot",
      async () => {
        if (!records.length) throw Error("Add references first.");
        const label =
          name.value
            .trim()
            .replace(/[^\p{L}\p{N} _-]/gu, "")
            .trim() || "Reading list";
        const file = await kit.save(
          `Papers - ${label}.json`,
          JSON.stringify({ format: "dyohelix-papers-1", name: label, records }),
          { references: records.length },
        );
        if (active()) {
          refresh();
          sourceFile.value = file.id;
        }
        return `Saved ${file.name}`;
      },
      "primary",
    );
    for (const fmt of ["ris", "bib"])
      button(
        saveRow,
        fmt === "ris" ? "Export RIS" : "Export BibTeX",
        async () => {
          if (!records.length) throw Error("Add references first.");
          await kit.export("references." + fmt, serialize(records, fmt));
        },
      );
    hint(
      local,
      "Open replaces the draft. Merge adds references. Save before leaving. Export the whole collection for Zotero.",
    );
    const online = add(panel, "div", "", "box");
    add(online, "h3", "Find references");
    hint(
      online,
      "Search sends your query or DOI to the selected public service (PubMed via NCBI). No account or fee. Avoid private data.",
    );
    const bar = row(online),
      provider = select(bar, "Search provider");
    for (const s of ["Europe PMC", "PubMed", "Crossref", "doi"])
      add(provider, "option", s === "doi" ? "DOI → Crossref" : s).value = s;
    const query = input(bar, "Keywords or DOI");
    async function call(op, q) {
      const result = await kit.call(op, q);
      if (result?.error) throw Error(result.error);
      return result;
    }
    const search = button(
      bar,
      "Search online",
      async () => {
        const q = query.value.trim();
        if (!q) throw Error("Enter keywords or a DOI.");
        results = [];
        drawResults();
        results = await call(provider.value, q);
        if (!active()) return;
        drawResults();
        return `${results.length} results · up to 15 per search.`;
      },
      "primary",
    );
    query.addEventListener("keydown", (e) => {
      if (e.key === "Enter") search.click();
    });
    const found = add(online, "div", "", "paper-list");
    function describe(parent, r) {
      const body = add(parent, "div");
      add(body, "strong", r.title);
      hint(
        body,
        [
          r.authors.slice(0, 3).join("; ") +
            (r.authors.length > 3 ? " et al." : ""),
          r.year,
          r.journal,
          r.doi,
          r.pmid && "PMID " + r.pmid,
          r.pmcid,
          r.source,
        ]
          .filter(Boolean)
          .join(" · "),
      );
      if (r.abstract) {
        const d = add(body, "details");
        add(d, "summary", "Abstract");
        add(d, "p", r.abstract);
      }
      return body;
    }
    function drawResults() {
      found.replaceChildren();
      if (results.length)
        button(found, "Add all results", () => append(results));
      for (const r of results) {
        const line = add(found, "div", "", "paper-entry");
        button(line, "Add", () => append([r]));
        describe(line, r);
      }
    }
    function append(items) {
      const before = records.length;
      records = merge(records, items);
      render();
      return `${records.length - before} added · duplicates merged. Save your snapshot.`;
    }
    const list = add(panel, "div", "", "box"),
      count = add(list, "h3");
    const actions = row(list);
    const filter = input(actions, "Filter references locally", 100);
    filter.addEventListener("input", render);
    const selected = () => records.filter((r) => checked.has(r));
    button(actions, "Compare selected", () => {
      const items = selected();
      if (items.length < 2 || items.length > 8)
        throw Error("Select 2–8 references.");
      comparison.replaceChildren();
      const table = add(comparison, "table");
      for (const key of [
        "title",
        "authors",
        "year",
        "journal",
        "doi",
        "pmid",
        "pmcid",
        "source",
        "abstract",
      ]) {
        const tr = add(table, "tr");
        add(tr, "th", key);
        for (const item of items)
          add(
            tr,
            "td",
            key === "authors"
              ? item.authors.join("; ") || "—"
              : item[key] || "—",
          );
      }
      return "Source metadata only. Missing fields shown as —.";
    });
    button(actions, "Remove selected", () => {
      records = records.filter((r) => !checked.has(r));
      checked.clear();
      render();
      return "Draft updated. Saved snapshots unchanged.";
    });
    const comparison = add(list, "div", "", "paper-compare"),
      entries = add(list, "div", "", "paper-list");
    function render() {
      for (const r of checked) if (!records.includes(r)) checked.delete(r);
      entries.replaceChildren();
      comparison.replaceChildren();
      const visible = records.filter((r) =>
        Object.values(r)
          .join(" ")
          .toLowerCase()
          .includes(filter.value.toLowerCase()),
      );
      count.textContent = `References · ${visible.length} of ${records.length}`;
      for (const r of visible) {
        const line = add(entries, "div", "", "paper-entry"),
          check = add(line, "input");
        check.type = "checkbox";
        check.setAttribute("aria-label", r.title);
        check.checked = checked.has(r);
        check.onchange = () => {
          if (check.checked) checked.add(r);
          else checked.delete(r);
          comparison.replaceChildren();
        };
        const body = describe(line, r);
        if (r.pmcid)
          button(body, "Use " + r.pmcid, () => {
            pmc.value = r.pmcid;
            reader.scrollIntoView({ block: "nearest" });
            return "PMCID filled. Review before downloading.";
          });
      }
    }
    const reader = add(panel, "div", "", "box");
    add(reader, "h3", "Open access & passage search");
    hint(
      reader,
      "Download sends only the PMCID to NCBI PMC Open Data on Amazon S3 (free, no account). Saves an eligible version 1 PDF to this project, up to 24 MiB. Check its license before reuse.",
    );
    const download = row(reader),
      pmc = input(download, "PMC identifier", 15);
    button(download, "Download OA PDF", async () => {
      const id = pmc.value.trim().toUpperCase();
      const result = await call("pdf", id);
      if (!active()) return;
      const f = await kit.save(`${id}.1.pdf`, new Uint8Array(result.bytes), {
        source: "PMC Open Data",
        pmcid: id,
        version: 1,
        license: result.license,
      });
      if (active()) {
        refresh();
        pdf.value = f.id;
      }
      return `Saved ${f.name} · ${result.license || "Check license"} · ${result.title}`;
    });
    const find = row(reader),
      pdf = select(find, "Passage source"),
      term = input(find, "Exact word or phrase", 160);
    button(
      find,
      "Find passages",
      async () => {
        output.replaceChildren();
        const q = term.value.trim();
        if (!q) throw Error("Enter a phrase.");
        const file = fileById(pdf);
        let hits = [];
        if (file) {
          await window.pdfReady;
          if (!active()) return;
          if (!window.pdfjsLib) throw Error("PDF reader unavailable.");
          const pages = await extractPDF(
            window.pdfjsLib,
            await kit.read(file.id),
            active,
          );
          hits = passages(pages, q, file.name).map((h) => ({
            ...h,
            source: `${file.name} · PDF p. ${h.page} · SHA-256 ${file.sha256}`,
          }));
        } else
          for (const r of records) {
            const [hit] = passages([r.abstract], q, r.title);
            if (hit)
              hits.push({
                ...hit,
                source: [
                  r.title,
                  r.year,
                  r.doi,
                  r.pmid && "PMID " + r.pmid,
                  r.pmcid,
                  r.abstractSource,
                  "abstract",
                ]
                  .filter(Boolean)
                  .join(" · "),
              });
            if (hits.length >= 30) break;
          }
        if (!active()) return;
        if (hits.length)
          button(output, "Save cited excerpts", async () => {
            await kit.save(
              "Excerpts.txt",
              hits.map((h) => `${h.source}\n“${h.quote}”`).join("\n\n"),
              { passages: hits.length },
            );
            return "Excerpts saved to project.";
          });
        for (const h of hits) {
          add(output, "blockquote", h.quote);
          hint(output, h.source);
        }
        return `${hits.length} matching pages or abstracts. Scanned PDFs may need OCR.`;
      },
      "primary",
    );
    hint(
      reader,
      "Offline · first match per abstract or PDF page, up to 30 excerpts. Searches the first 100 pages of selectable text. Verify quotations against the original.",
    );
    const output = add(reader, "div");
    function refresh() {
      const old = sourceFile.value,
        oldPdf = pdf.value;
      pdf.replaceChildren();
      sourceFile.replaceChildren();
      add(pdf, "option", "Collection abstracts").value = "";
      for (const f of [...kit.project.files].reverse()) {
        const label = `${f.name} · ${f.created}`;
        if (/\.pdf$/i.test(f.name)) add(pdf, "option", label).value = f.id;
        else if (
          /\.(ris|bib|bibtex)$/i.test(f.name) ||
          /^Papers .*\.json$/i.test(f.name)
        )
          add(sourceFile, "option", label).value = f.id;
      }
      if (old) sourceFile.value = old;
      if (oldPdf) pdf.value = oldPdf;
    }
    refresh();
    render();
    if (kit.file) {
      if (/\.pdf$/i.test(kit.file.name)) pdf.value = kit.file.id;
      else if ([...sourceFile.options].some((o) => o.value === kit.file.id))
        sourceFile.value = kit.file.id;
    }
  };
})();
