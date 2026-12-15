const catalog = require("./catalog.json");
const home = "https://github.com/H-Lupercal/godsgate";
for (const [name, use] of [
  [
    "Leaf mask",
    "Teach a color classifier to separate leaf pixels from a plain background.",
  ],
  [
    "Specimen palette",
    "Find the main colors in a specimen photograph using k-means.",
  ],
])
  catalog.unshift({
    name,
    use,
    url: home,
    kind: "AI",
    area: "Plant phenotyping & biodiversity models",
    verified: true,
    access: "Built in",
  });
const actions = {
  "Leaf mask": ["Offline", "Leaf photo", ""],
  "Specimen palette": ["Offline", "Specimen photo", ""],
  GBIF: ["api.gbif.org", "Scientific name", "Quercus robur"],
  "iNaturalist API": ["api.inaturalist.org", "Taxon name", "Quercus robur"],
  UniProt: ["rest.uniprot.org", "Protein accession", "P69905"],
  "AlphaFold DB": ["alphafold.ebi.ac.uk", "Protein accession", "P69905"],
  "RCSB Data API": ["data.rcsb.org", "PDB identifier", "4HHB"],
  Crossref: ["api.crossref.org", "DOI", "10.1038/s41586-021-03819-2"],
  OpenAlex: ["api.openalex.org", "Paper search", "Quercus robur"],
  "Pl@ntNet API": ["my-api.plantnet.org", "Plant photo", ""],
  Ollama: [
    "Loopback",
    "Describe a task to find tools",
    "Measure the area of a leaf in a photo",
  ],
};
const descriptions = {
  GBIF: "Match a scientific name and check its taxonomic status.",
  "iNaturalist API": "Find taxa and common names by keyword.",
  OpenAlex: "Search scholarly works by topic.",
  Ollama: "Use a downloaded model to find tools by task.",
};
for (const t of catalog)
  if (Object.hasOwn(descriptions, t.name)) t.use = descriptions[t.name];
const keys = ["Pl@ntNet API", "OpenAlex"];
const validPort = (p) => Number.isInteger(p) && p >= 1024 && p <= 65535;
async function request(url, opt = {}, fetcher = fetch) {
  const res = await fetcher(url, {
    ...opt,
    headers: {
      "User-Agent": "Fieldkit/0.3.1 (https://github.com/H-Lupercal/godsgate)",
      Accept: "application/json",
      ...opt.headers,
    },
    redirect: "error",
    signal: AbortSignal.timeout(opt.method === "POST" ? 90000 : 18000),
  });
  if (!res.ok)
    throw new Error(
      "Provider returned HTTP " +
        res.status +
        (res.status === 429 ? " (quota or rate limit)." : "."),
    );
  let size = 0,
    parts = [];
  for await (const b of res.body) {
    size += b.length;
    if (size > 5_000_000) throw new Error("Result too large.");
    parts.push(b);
  }
  return JSON.parse(Buffer.concat(parts).toString());
}
function local(port) {
  if (!validPort(port)) throw Error("Unknown local port");
  return `http://127.0.0.1:${port}/api/`;
}
async function models(port) {
  const body = await request(local(port) + "tags");
  return body.models
    .filter((m) => !m.remote_host && !m.remote_model && !/cloud/i.test(m.name))
    .map((m) => m.name);
}
async function run(name, input, ctx = {}, fetcher = fetch) {
  if (!Object.hasOwn(actions, name)) throw Error("Not a connector");
  const host = actions[name][0],
    base = "https://" + host;
  if (keys.includes(name) && !ctx.key)
    throw Error("Add a key in Connections first.");
  if (name === "Pl@ntNet API") {
    if (
      !(input instanceof Uint8Array) ||
      input.length > 4000000 ||
      input[0] !== 255 ||
      input[1] !== 216
    )
      throw Error("Please choose a small JPEG.");
    const form = new FormData();
    form.append(
      "images",
      new Blob([input], { type: "image/jpeg" }),
      "plant.jpg",
    );
    form.append("organs", "auto");
    const data = await request(
      base + "/v2/identify/all?api-key=" + encodeURIComponent(ctx.key),
      { method: "POST", body: form },
      fetcher,
    );
    return data.results
      .slice(0, 8)
      .map((r) => ({ name: r.species.scientificName, score: r.score }));
  }
  if (typeof input !== "string" || !input.trim() || input.length > 300)
    throw Error("Enter 1 to 300 characters.");
  const s = input.trim(),
    q = encodeURIComponent(s);
  let route;
  switch (name) {
    case "GBIF":
      route = "/v1/species/match?name=" + q;
      break;
    case "iNaturalist API":
      route = "/v1/taxa?per_page=6&q=" + q;
      break;
    case "UniProt":
    case "AlphaFold DB":
      if (!/^[a-z0-9]{6,10}$/i.test(s)) throw Error("Check accession");
      route =
        name === "UniProt"
          ? "/uniprotkb/" + s.toUpperCase() + ".json"
          : "/api/prediction/" + s.toUpperCase();
      break;
    case "RCSB Data API":
      if (!/^[a-z0-9]{4}$/i.test(s)) throw Error("Check PDB ID");
      route = "/rest/v1/core/entry/" + s.toUpperCase();
      break;
    case "Crossref":
      if (!/^10\.\d{4,9}\/\S+$/.test(s)) throw Error("Check DOI");
      route = "/works/" + q;
      break;
    case "OpenAlex":
      route =
        "/works?per_page=6&select=id,title,publication_year,doi&search=" +
        q +
        "&api_key=" +
        encodeURIComponent(ctx.key);
      break;
    case "Ollama": {
      const list = await models(ctx.port);
      if (!list.includes(ctx.model))
        throw Error("Choose a downloaded model first.");
      const options = catalog
        .map((t) =>
          Object.hasOwn(actions, t.name) ? t.name + ": " + t.use : t.name,
        )
        .join(" | ");
      const ai = await request(local(ctx.port) + "generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          model: ctx.model,
          think: false,
          stream: false,
          format: {
            type: "object",
            properties: {
              tools: { type: "array", items: { type: "string" }, maxItems: 5 },
            },
            required: ["tools"],
          },
          prompt: `Select up to five exact names from this tool directory: ${options}\nFor this task: ${s}`,
          options: { num_predict: 250 },
        }),
      });
      return {
        tools: JSON.parse(ai.response)
          .tools.filter((n) => catalog.some((t) => t.name === n))
          .slice(0, 5),
      };
    }
    default:
      throw Error("Run this tool locally");
  }
  const data = await request(base + route, {}, fetcher);
  switch (name) {
    case "GBIF":
      return {
        name: data.scientificName,
        match: data.matchType,
        rank: data.rank,
        status: data.status,
        family: data.family,
        confidence: data.confidence,
        gbifID: data.usageKey,
      };
    case "iNaturalist API":
      return data.results.map((t) => ({
        name: t.name,
        rank: t.rank,
        id: t.id,
        common: t.preferred_common_name,
      }));
    case "UniProt":
      return {
        accession: data.primaryAccession,
        organism: data.organism.scientificName,
        protein: data.proteinDescription?.recommendedName?.fullName?.value,
        length: data.sequence?.length,
        record: data.entryType,
      };
    case "AlphaFold DB":
      return data.slice(0, 8).map((t) => ({
        prediction: t.entryId || t.modelEntityId,
        description: t.uniprotDescription,
        organism: t.organismScientificName,
        confidence: t.globalMetricValue,
        model: t.toolUsed,
      }));
    case "RCSB Data API":
      return {
        title: data.struct.title,
        method: data.exptl?.[0]?.method,
        resolution: data.rcsb_entry_info?.resolution_combined,
        entry: data.entry?.id,
      };
    case "Crossref":
      return {
        title: data.message.title?.[0],
        journal: data.message["container-title"]?.[0],
        date: data.message.published?.["date-parts"]?.[0],
        doi: data.message.DOI,
      };
    case "OpenAlex":
      return data.results.map(({ title, publication_year, doi }) => ({
        title,
        year: publication_year,
        doi,
      }));
  }
}
module.exports = { catalog, actions, keys, validPort, models, run };
