// Query language: terms are ANDed, `a|b` is OR, a leading `-` negates, `*` is a wildcard.
const ALIASES = {
  拼音: "pinyin", py: "pinyin", 部首: "radical", 部外: "radical_extra", 笔画: "strokes",
  结构: "structure", 五行: "wuxing", 吉凶: "jixiong", 笔顺: "stroke_order", 五笔: "wubi",
  仓颉: "cangjie", 四角: "sijiao", 部件: "components", 繁体: "traditional",
  异体: "variants", 字: "char", 义: "text",
};
const FIELDS = new Set(Object.values(ALIASES));
const NUMERIC = new Set(["strokes", "radical_extra"]);
const SUBSTRING = new Set(["structure", "components", "text"]);

const toneless = (text) =>
  text.normalize("NFD").replace(/[\u0300\u0301\u0304\u030c]/g, "")
    .normalize("NFC").replaceAll("ü", "v");
const escape = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const wildcard = (text) => new RegExp(`^${text.split("*").map(escape).join(".*")}$`, "iu");

function predicate(field, wanted) {
  if (NUMERIC.has(field)) {
    const range = wanted.match(/^(\d*)(-?)(\d*)$/);
    if (!range) throw new Error(`数值应写成 6、5-8、5- 或 -8：${wanted}`);
    const [, low, dash, high] = range;
    const min = Number(low);
    const max = dash ? Number(high || Infinity) : min;
    return (value) => value >= min && value <= max;
  }
  if (SUBSTRING.has(field)) return (value) => value.includes(wanted);
  const pattern = wildcard(wanted.normalize("NFC"));
  if (field !== "pinyin") return (value) => pattern.test(value);
  const fold = wanted === toneless(wanted) ? toneless : (text) => text;
  return (value) => pattern.test(fold(value));
}

function parseTerm(raw) {
  const negated = raw.startsWith("-") && raw.length > 1;
  const term = negated ? raw.slice(1) : raw;
  const [, name, value] = term.match(/^([^:：]+)[:：](.+)$/) ?? [];
  if (!name && /\p{Script=Han}/u.test(term)) {
    const test = (entry) =>
      [entry.char, ...(entry.traditional ?? [])].some((char) => term.includes(char));
    return { negated, test };
  }
  const field = name ? ALIASES[name] ?? name : "pinyin";
  if (!FIELDS.has(field)) throw new Error(`未知字段：${name}`);
  const options = (value ?? term).split("|").filter(Boolean)
    .map((wanted) => predicate(field, wanted));
  const test = (entry) =>
    [entry[field] ?? []].flat().some((item) => options.some((option) => option(item)));
  return { negated, test, field };
}

export function compile(input) {
  const terms = input.trim().split(/\s+/).filter(Boolean).map(parseTerm);
  return {
    needsText: terms.some((term) => term.field === "text"),
    match: (entry) => terms.every((term) => term.test(entry) !== term.negated),
  };
}

// Characters to look up on the site: typed ones, or those read as a typed pinyin, that are
// not stored yet. `initials` lists syllables for which `table` can't name any character.
export function lookupCandidates(input, stored, table) {
  const terms = input.trim().split(/\s+/).filter((t) => t && !/^-|[:：]/.test(t));
  const typed = terms.join("").match(/\p{Script=Han}/gu) ?? [];
  const initials = new Set();
  const spelled = terms.filter((t) => /^[\p{Script=Latin}*]+$/u.test(t)).flatMap((term) => {
    const { match } = compile(term);
    const found = [...table.values()].filter((e) => match(e) && !stored.has(e.char));
    const letter = toneless(term[0]).toLowerCase();
    if (!found.length && /[a-hj-tw-z]/.test(letter)) initials.add(letter);
    return found.map((e) => e.char);
  });
  const chars = [...new Set([...typed, ...spelled])].filter((c) => !stored.has(c));
  return { chars, initials: [...initials] };
}
