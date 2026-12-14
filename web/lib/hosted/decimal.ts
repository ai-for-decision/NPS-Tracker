/**
 * Exact decimal arithmetic for the hosted X-ray, so its numbers match the API's Python Decimal results to the
 * last digit: values are BigInt / 10^scale, rounding is half-to-even (Python's round() on a Decimal).
 */
export interface Dec { n: bigint; s: number }  // value = n / 10^s

const P = (k: number) => 10n ** BigInt(k);
export const ZERO: Dec = { n: 0n, s: 0 };
export const dec = (n: bigint | number, s = 0): Dec => ({ n: BigInt(n), s });

/** "123.45", "1e+16", "-0.5", "7" -> exact value. Throws on anything else. */
export function parseDec(raw: string): Dec {
  const m = raw.trim().match(/^([+-]?)(\d*)(?:\.(\d*))?(?:[eE]([+-]?\d+))?$/);
  if (!m || (!m[2] && !m[3])) throw new Error(`not a number: ${raw}`);
  const frac = m[3] ?? "";
  let n = BigInt((m[2] || "0") + frac);
  let s = frac.length - Number(m[4] ?? 0);
  if (s < 0) { n *= P(-s); s = 0; }
  return { n: m[1] === "-" ? -n : n, s };
}

const up = (a: Dec, s: number) => a.n * P(s - a.s);
export const add = (a: Dec, b: Dec): Dec => { const s = Math.max(a.s, b.s); return { n: up(a, s) + up(b, s), s }; };
export const mul = (a: Dec, b: Dec): Dec => ({ n: a.n * b.n, s: a.s + b.s });
export const cmp = (a: Dec, b: Dec) => { const s = Math.max(a.s, b.s); const x = up(a, s), y = up(b, s); return x < y ? -1 : x > y ? 1 : 0; };
export const isZero = (a: Dec) => a.n === 0n;
export const sum = (xs: Dec[]) => xs.reduce(add, ZERO);
export const min = (a: Dec, b: Dec) => (cmp(a, b) <= 0 ? a : b);

/** numer/denom rounded half-to-even to an integer (denom > 0). */
function roundHalfEven(numer: bigint, denom: bigint): bigint {
  const neg = numer < 0n;
  const a = neg ? -numer : numer;
  let q = a / denom;
  const r2 = (a % denom) * 2n;
  if (r2 > denom || (r2 === denom && q % 2n === 1n)) q += 1n;
  return neg ? -q : q;
}

/** (a / b) * k rounded half-to-even to dp decimals, as an exact value. */
export function quot(a: Dec, b: Dec, dp: number, k: bigint = 1n): Dec {
  // a/b = (a.n / 10^a.s) / (b.n / 10^b.s) = a.n * 10^b.s / (b.n * 10^a.s)
  let numer = a.n * P(b.s) * k * P(dp);
  let denom = b.n * P(a.s);
  if (denom < 0n) { numer = -numer; denom = -denom; }
  return { n: roundHalfEven(numer, denom), s: dp };
}

/** x rounded half-to-even to dp decimals. */
export const round = (x: Dec, dp: number): Dec => (x.s <= dp ? x : { n: roundHalfEven(x.n, P(x.s - dp)), s: dp });

/** The plain decimal string of x. */
export function str(x: Dec): string {
  const neg = x.n < 0n;
  let d = (neg ? -x.n : x.n).toString();
  if (x.s > 0) { d = d.padStart(x.s + 1, "0"); d = `${d.slice(0, -x.s)}.${d.slice(-x.s)}`; }
  return (neg ? "-" : "") + d;
}

/** Python's float(round(Decimal(x), dp)): the nearest double to the rounded value. */
export const f = (x: Dec, dp: number): number => Number(str(round(x, dp)));
