(() => {
  function profile(rows) {
    if (!rows.length || Object.keys(rows[0]).length > 512)
      throw Error("Choose a nonempty table with at most 512 columns.");
    return Object.keys(rows[0]).map((column) => {
      let count = 0,
        missing = 0,
        mean = 0,
        min = Infinity,
        max = -Infinity;
      for (const r of rows) {
        const raw = String(r[column] ?? "").trim();
        if (!raw) {
          missing++;
          continue;
        }
        const n = Number(raw);
        if (!Number.isFinite(n)) continue;
        mean += (n - mean) / ++count;
        min = Math.min(min, n);
        max = Math.max(max, n);
      }
      return {
        column,
        rows: rows.length,
        missing,
        numeric: count,
        mean: count ? mean : null,
        min: count ? min : null,
        max: count ? max : null,
      };
    });
  }
  function figure(rows) {
    const [x, y] = profile(rows).filter((c) => c.numeric >= 2);
    if (!y) throw Error("A scatter plot needs two numeric columns.");
    const xml = (s) =>
      s
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;");
    const scale = (v, c) => (Number(v) - c.min) / (c.max - c.min || 1);
    const points = rows.filter((r) =>
      [x, y].every(
        (c) =>
          String(r[c.column] ?? "").trim() &&
          Number.isFinite(Number(r[c.column])),
      ),
    );
    if (!points.length || points.length > 10000)
      throw Error("Choose a table with 1 to 10,000 complete numeric pairs.");
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 510" width="800" height="510"><rect width="800" height="510" fill="#fff"/><g font-family="sans-serif" fill="#153d33"><text x="80" y="32">${xml(y.column)} vs ${xml(x.column)} · n=${points.length}</text><path d="M100 55V430H760" fill="none" stroke="#153d33"/><text x="95" y="65" text-anchor="end">${y.max}</text><text x="95" y="430" text-anchor="end">${y.min}</text><text x="100" y="455">${x.min}</text><text x="760" text-anchor="end" y="455">${x.max}</text><text x="430" y="485" text-anchor="middle">${xml(x.column)}</text><text transform="translate(25 240) rotate(-90)" text-anchor="middle">${xml(y.column)}</text>${points.map((p) => `<circle cx="${100 + 660 * scale(p[x.column], x)}" cy="${430 - 375 * scale(p[y.column], y)}" r="4" fill="#b65332" opacity=".7"/>`).join("")}</g></svg>`;
  }
  if (typeof module !== "undefined") module.exports = { profile, figure };
  else window.FieldAnalysis = { profile, figure };
})();
