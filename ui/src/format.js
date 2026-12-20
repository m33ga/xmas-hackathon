// Presentation helpers: readable provision labels, dates and word-level diffs.
const acts = {
  cp: "Codul penal",
  cpp: "Codul de procedură penală",
  cc: "Codul contravențional",
  cf: "Codul fiscal",
  civ: "Codul civil",
  cm: "Codul muncii",
  const: "Constituția",
};
const actTypes = {
  lege: "Legea",
  lo: "Legea organică",
  hp: "Hotărârea Parlamentului",
  hg: "Hotărârea Guvernului",
};
const superscript = (value) =>
  value.replace(/\d/g, (digit) => "⁰¹²³⁴⁵⁶⁷⁸⁹"[digit]);

export function actName(code) {
  if (acts[code]) return acts[code];
  // the State Register's consolidated text, used as a layer of the corpus (`registru-2019-985`)
  if (/^registru-\d{4}-\d+$/.test(code || ""))
    return "Registrul de stat al actelor juridice";
  const match = /^([a-z]+)-(\d{4})-(\d+)$/.exec(code || "");
  if (match)
    return (
      (actTypes[match[1]] || match[1]) + " nr. " + match[3] + "/" + match[2]
    );
  return code || "";
}

function unitName(unit) {
  const match = /^(art|alin|lit|pct)-([0-9a-z]+)(?:-(\d+))?$/.exec(unit);
  if (!match) return unit;
  const [, kind, number, sup] = match;
  const value = number + (sup ? superscript(sup) : "");
  return {
    art: "art. " + value,
    alin: "alin. (" + value + ")",
    lit: "lit. " + value + ")",
    pct: "pct. " + value + ")",
  }[kind];
}

// "md/cp/art-106-1/alin-2" -> { act: "Codul penal", unit: "art. 106¹ alin. (2)" }
export function provisionParts(id) {
  const [path] = String(id || "").split("@");
  const parts = path.split("/");
  if (parts[0] !== "md" || parts.length < 2) return { act: "", unit: path };
  return {
    act: actName(parts[1]),
    unit: parts.slice(2).map(unitName).join(" "),
  };
}

export function provisionLabel(id) {
  const { act, unit } = provisionParts(id);
  return [act, unit].filter(Boolean).join(", ");
}

export function formatDate(value, style = "long") {
  if (!/^\d{4}-\d{2}-\d{2}/.test(value || "")) return value || "";
  return new Date(value.slice(0, 10) + "T12:00:00").toLocaleDateString(
    "ro-MD",
    style === "short"
      ? { day: "2-digit", month: "2-digit", year: "numeric" }
      : { day: "numeric", month: "long", year: "numeric" },
  );
}

export function formatDateTime(value) {
  if (!/^\d{4}-\d{2}-\d{2}T/.test(value || "")) return formatDate(value);
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("ro-MD", {
    day: "numeric",
    month: "long",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Europe/Chisinau",
  });
}

// Word diff on whitespace-separated tokens, as [{ kind: "same"|"del"|"ins", text }].
export function wordDiff(before, after) {
  const a = before.split(/(\s+)/);
  const b = after.split(/(\s+)/);
  if (a.length * b.length > 1_000_000)
    return [
      { kind: "del", text: before },
      { kind: "ins", text: after },
    ];
  const table = Array.from(
    { length: a.length + 1 },
    () => new Uint32Array(b.length + 1),
  );
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--)
      table[i][j] =
        a[i] === b[j]
          ? table[i + 1][j + 1] + 1
          : Math.max(table[i + 1][j], table[i][j + 1]);
  const out = [];
  const push = (kind, text) => {
    const last = out[out.length - 1];
    if (last && last.kind === kind) last.text += text;
    else out.push({ kind, text });
  };
  let i = 0,
    j = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) {
      push("same", a[i]);
      i++;
      j++;
    } else if (table[i + 1][j] >= table[i][j + 1]) push("del", a[i++]);
    else push("ins", b[j++]);
  }
  while (i < a.length) push("del", a[i++]);
  while (j < b.length) push("ins", b[j++]);
  return out;
}

export const riskBand = (score) =>
  score == null
    ? "none"
    : score >= 50
      ? "high"
      : score >= 20
        ? "medium"
        : "low";
