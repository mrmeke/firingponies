const INITIAL = "g kk n d tt r m b pp s ss - j jj ch k t p h".split(" ").map((x) => x.replace("-", ""));
const VOWEL = "a ae ya yae eo e yeo ye o wa wae oe yo u wo we wi yu eu ui i".split(" ");
const FINAL = "- k k k n n n t l k m l l l p l m p p t t ng t t k t p t".split(" ").map((x) => x.replace("-", ""));
// A closing consonant is said with the next syllable when that one starts with a vowel.
const CARRIED: Record<number, string> = { 1: "g", 2: "kk", 4: "n", 7: "d", 8: "r", 16: "m", 17: "b", 19: "s", 20: "ss", 22: "j", 23: "ch", 24: "k", 25: "t", 26: "p" };

/** A plain reading of Korean script, syllable by syllable. Null when there is none. It is a reading aid, not an official English name. */
export function roman(name: string | null | undefined): string | null {
  if (!name || !/[가-힣]/.test(name)) return null;
  const codes = [...name].map((c) => (c >= "가" && c <= "힣" ? c.charCodeAt(0) - 0xac00 : null));
  let out = "";
  [...name].forEach((c, i) => {
    const code = codes[i];
    if (code == null) return void (out += c);
    const next = codes[i + 1];
    const last = code % 28;
    const open = next != null && Math.floor(next / 588) === 11 && CARRIED[last];
    out += INITIAL[Math.floor(code / 588)] + VOWEL[Math.floor((code % 588) / 28)] + (open ? open : FINAL[last]);
  });
  return out.replace(/(^|\s)([a-z])/g, (_, a, b) => a + b.toUpperCase());
}
