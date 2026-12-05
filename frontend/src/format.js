// Pure helpers (tested by test/format.test.mjs without a browser).
export const GEN = 10n ** 18n;
export const big = (x) => BigInt(x ?? 0);
export function gen(wei, digits = 4) {
  const w = big(wei);
  const whole = w / GEN;
  const frac = (w % GEN).toString().padStart(18, "0").slice(0, digits).replace(/0+$/, "");
  return frac ? `${whole}.${frac}` : `${whole}`;
}
export function toWei(text) {
  const [a, b = ""] = String(text).trim().split(".");
  if (!/^\d+$/.test(a || "0") || !/^\d*$/.test(b)) throw new Error("not an amount: " + text);
  return big(a || 0) * GEN + big((b + "0".repeat(18)).slice(0, 18));
}

export function label(url) {
  const m = /^https:\/\/raw\.githubusercontent\.com\/([^/]+)\/([^/]+)\/([^/]+)\/(.+)$/.exec(url);
  if (m) return `${m[2]}@${m[3].slice(0, 7)}: ${m[4].split("/").slice(-2).join("/")}`;
  try {
    const u = new URL(url);
    const tail = u.pathname.split("/").filter(Boolean).slice(-2).join("/");
    return u.host + (tail ? "/…/" + tail : "");
  } catch {
    return url;
  }
}
