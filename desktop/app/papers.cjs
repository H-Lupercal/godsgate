const ncbi = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/";
const crossref = "https://api.crossref.org/works";
const limit = 15;
const clean = (v, max = 1000) =>
  String(v ?? "")
    .slice(0, max)
    .replace(/<[^<>]{1,200}>/g, " ")
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ")
    .trim();
const names = (a, fn) =>
  Array.isArray(a)
    ? a
        .slice(0, 80)
        .map((x) => clean(fn(x), 160))
        .filter(Boolean)
    : [];
function normalize(source, row) {
  let data;
  if (source === "PubMed") {
    const id = (type) => row.articleids?.find((i) => i.idtype === type)?.value;
    data = {
      title: row.title,
      authors: names(row.authors, (x) => x.name),
      journal: row.fulljournalname,
      year: row.pubdate?.match(/\d{4}/)?.[0],
      pmid: row.uid,
      doi: id("doi"),
      pmcid: id("pmc"),
    };
  } else if (source === "Europe PMC") {
    const authors = names(
      row.authorList?.author,
      (x) => x.fullName || x.collectiveName,
    );
    data = {
      title: row.title,
      authors: authors.length
        ? authors
        : names(row.authorString?.split(", "), (x) => x),
      journal: row.journalInfo?.journal?.title || row.journalTitle,
      year: row.pubYear,
      pmid: row.pmid,
      doi: row.doi,
      pmcid: row.pmcid,
      abstract: row.abstractText,
    };
  } else {
    data = {
      title: row.title?.[0],
      authors: names(
        row.author,
        (x) => x.name || [x.family, x.given].filter(Boolean).join(", "),
      ),
      journal: row["container-title"]?.[0],
      year: row.published?.["date-parts"]?.[0]?.[0],
      doi: row.DOI,
      abstract: row.abstract,
    };
  }
  for (const key of Object.keys(data))
    if (key !== "authors")
      data[key] = clean(data[key], key === "abstract" ? 12000 : 1000);
  return { ...data, source };
}
async function request(url, signal, pdf = false) {
  const res = await fetch(url, {
    signal,
    redirect: "error",
    credentials: "omit",
    headers: { "User-Agent": "dyohelix/0.4.1 (literature search)" },
  });
  const max = (pdf ? 24 : 3) * 1024 * 1024;
  if (!res.ok || !res.body || Number(res.headers.get("content-length")) > max) {
    await res.body?.cancel();
    throw Error();
  }
  const chunks = [];
  let size = 0;
  for await (const part of res.body) {
    size += part.byteLength;
    if (size > max) throw Error();
    chunks.push(part);
  }
  const bytes = Buffer.concat(chunks, size);
  if (!pdf) return JSON.parse(bytes.toString("utf8"));
  if (bytes.toString("ascii", 0, 5) !== "%PDF-") throw Error();
  return new Uint8Array(bytes);
}
let busy = false;
module.exports.handle = async function handle(op, args) {
  if (
    !Array.isArray(args) ||
    args.length !== 1 ||
    typeof args[0] !== "string" ||
    args[0].length > 500 ||
    !args[0].trim() ||
    /[\x00-\x1f\x7f]/.test(args[0])
  )
    return { error: "Enter a single line of 1–500 characters." };
  if (busy)
    return { error: "Wait for the current literature request to finish." };
  busy = true;
  try {
    const q = args[0].trim();
    const signal = AbortSignal.timeout(op === "pdf" ? 35000 : 22000);
    const get = (url) => request(url, signal);
    let rows;
    switch (op) {
      case "pdf": {
        if (!/^PMC[1-9]\d{0,11}$/.test(q))
          return { error: "Enter a PMCID, e.g. PMC3257301." };
        const base = `https://pmc-oa-opendata.s3.amazonaws.com/${q}.1/${q}.1`;
        const info = await get(base + ".json");
        if (
          info.pmcid !== q ||
          info.is_pmc_openaccess !== true ||
          info.is_retracted === true ||
          !info.pdf_url
        )
          return { error: "Not an eligible open-access PDF." };
        return {
          bytes: await request(base + ".pdf", signal, true),
          license: clean(info.license_code, 80),
          title: clean(info.title),
        };
      }
      case "PubMed": {
        const result = await get(
          ncbi +
            "esearch.fcgi?" +
            new URLSearchParams({
              db: "pubmed",
              term: q,
              retmax: limit,
              retmode: "json",
              sort: "relevance",
            }),
        );
        const ids = result.esearchresult.idlist
          .slice(0, limit)
          .filter((id) => /^\d{1,12}$/.test(id));
        if (!ids.length) return [];
        await new Promise((resolve) => setTimeout(resolve, 350));
        const summary = await get(
          ncbi +
            "esummary.fcgi?" +
            new URLSearchParams({
              db: "pubmed",
              id: ids.join(","),
              retmode: "json",
            }),
        );
        rows = ids.map((id) => ({ ...summary.result[id], uid: id }));
        break;
      }
      case "Europe PMC":
        rows = (
          await get(
            "https://www.ebi.ac.uk/europepmc/webservices/rest/search?" +
              new URLSearchParams({
                query: q,
                format: "json",
                resultType: "core",
                pageSize: limit,
              }),
          )
        ).resultList.result;
        break;
      case "Crossref":
        rows = (
          await get(
            crossref + "?" + new URLSearchParams({ query: q, rows: limit }),
          )
        ).message.items;
        break;
      case "doi": {
        const doi = q.replace(/^https?:\/\/(?:dx\.)?doi\.org\//i, "");
        if (!/^10\.\d{4,9}\/[^\s]+$/.test(doi))
          return { error: "Enter a DOI like 10.1038/s41586-021-03819-2." };
        rows = [(await get(crossref + "/" + encodeURIComponent(doi))).message];
        break;
      }
      default:
        return { error: "Unsupported literature request." };
    }
    return rows
      .slice(0, limit)
      .map((row) => normalize(op === "doi" ? "Crossref" : op, row))
      .filter((row) => row.title);
  } catch {
    return {
      error:
        op === "pdf"
          ? "PMC open-access PDF unavailable, too large (24 MiB), or network failed. Try importing a local PDF."
          : "No usable response. Check the query, network or service limits and retry.",
    };
  } finally {
    busy = false;
  }
};
