// Both routines consume opaque RGBA pixels. Train on the current image, no network or stored weights.
function centroid(points) {
  if (!points.length) throw Error("Select both classes");
  return [0, 1, 2].map(
    (k) => points.reduce((s, p) => s + p[k], 0) / points.length,
  );
}
function dist(p, i, c) {
  return (p[i] - c[0]) ** 2 + (p[i + 1] - c[1]) ** 2 + (p[i + 2] - c[2]) ** 2;
}
function mask(p, positive, negative) {
  const a = centroid(positive),
    b = centroid(negative),
    bits = new Uint8Array(p.length / 4);
  if (dist(a, 0, b) < 1) throw Error("Pick two different colors");
  for (let i = 0; i < p.length; i += 4)
    bits[i / 4] = Number(dist(p, i, a) < dist(p, i, b));
  return bits;
}
function palette(p) {
  const count = p.length / 4,
    centers = [Array.from(p.slice(0, 3))];
  const nearest = (i) => {
    let best = 0;
    for (let k = 1; k < centers.length; k++)
      if (dist(p, i, centers[k]) < dist(p, i, centers[best])) best = k;
    return best;
  };
  const stride = 4 * Math.max(1, Math.floor(count / 9000));
  for (let k = 1; k < 5; k++) {
    let far = 0,
      index = 0;
    for (let i = 0; i < p.length; i += stride) {
      const d = dist(p, i, centers[nearest(i)]);
      if (d > far) {
        far = d;
        index = i;
      }
    }
    if (far === 0) break;
    centers.push(Array.from(p.slice(index, index + 3)));
  }
  let sums;
  for (let step = 0; step <= 8; step++) {
    sums = centers.map(() => [0, 0, 0, 0]);
    for (let i = 0; i < p.length; i += step === 8 ? 4 : stride) {
      const a = sums[nearest(i)];
      a[3]++;
      for (let j = 0; j < 3; j++) a[j] += p[i + j];
    }
    sums.forEach((a, k) => {
      if (a[3]) centers[k] = a.slice(0, 3).map((v) => v / a[3]);
    });
  }
  return centers
    .map((c, k) => ({
      color:
        "#" +
        c.map((v) => Math.round(v).toString(16).padStart(2, "0")).join(""),
      pixels: sums[k][3],
      percent: +((100 * sums[k][3]) / count).toFixed(2),
    }))
    .filter((x) => x.pixels)
    .sort((a, b) => b.pixels - a.pixels);
}
if (typeof module !== "undefined") module.exports = { mask, palette };
