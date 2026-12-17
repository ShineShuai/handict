// What the character list can be narrowed by: names, the values an entry offers, their meaning.

// Tags of the site's 是否常用 field, which are often stored run together.
const TAGS = {
  最常用字: ["最常用字 · 约500", "现代汉语常用字表（1988）里最常用的约 500 字"],
  常用字: ["常用字 · 2500", "现代汉语常用字表的常用部分，2500 字"],
  次常用字: ["次常用字 · 1000", "现代汉语常用字表的次常用部分，1000 字"],
  现通表: ["现通表 · 7000", "现代汉语通用字表（1988），7000 字"],
  标准字体: ["标准字体 · 台4808", "一般指台湾《常用国字标准字体表》，4808 字"],
};
const TAG = new RegExp(`(${Object.keys(TAGS).sort((a, b) => b.length - a.length).join("|")})|\\s+`);

// Levels of 通用规范汉字表 (2013), known from a character's number in it.
const LEVELS = {
  一级: ["一级字 · 常用3500", "通用规范汉字表一级字：常用字，3500 字"],
  二级: ["二级字 · 3000", "通用规范汉字表二级字：使用度次于一级，3000 字"],
  三级: ["三级字 · 人名地名等", "通用规范汉字表三级字：人名、地名、术语和文言用字，1605 字"],
};

const TONES = { 1: "一声 ā", 2: "二声 á", 3: "三声 ǎ", 4: "四声 à", 5: "轻声" };
const MARKS = { "\u0304": "1", "\u0301": "2", "\u030c": "3", "\u0300": "4" };

export function toneOf(pinyin) {
  const mark = pinyin.normalize("NFD").match(/[\u0304\u0301\u030c\u0300]/);
  return mark ? MARKS[mark[0]] : pinyin.match(/[1-4]/)?.[0] ?? "5";
}

export function levelOf(number) {
  const n = Number.parseInt(number, 10);
  if (!(n >= 1 && n <= 8105)) return null;
  if (n <= 3500) return "一级";
  return n <= 6500 ? "二级" : "三级";
}

const pick = (table, i) => Object.fromEntries(Object.entries(table).map(([k, v]) => [k, v[i]]));

export const FILTERS = {
  radical: { label: "部首" },
  strokes: { label: "总笔画", multiple: true },
  structure: { label: "结构" },
  tone: {
    label: "音调", names: TONES,
    values: (e) => (e.pinyin ?? []).filter(Boolean).map(toneOf),
  },
  wuxing: { label: "五行" },
  jixiong: { label: "吉凶" },
  frequency: {
    label: "常用度", wide: true, names: pick(TAGS, 0), notes: pick(TAGS, 1),
    values: (e) => String(e.frequency ?? "").split(TAG),
  },
  level: {
    label: "字级", wide: true, names: pick(LEVELS, 0), notes: pick(LEVELS, 1),
    values: (e) => [levelOf(e.tgh)],
  },
};

export function valuesOf(entry, key) {
  const values = FILTERS[key].values?.(entry) ?? [entry[key]];
  return [...new Set(values.filter((v) => v != null && v !== "").map(String))];
}

// Named values in their listed order, then the rest by pinyin or number.
export function sortValues(key, values) {
  const order = Object.keys(FILTERS[key].names ?? {});
  const rank = (value) => (order.indexOf(value) + 1) || order.length + 1;
  return [...values].sort(
    (a, b) => rank(a) - rank(b) || a.localeCompare(b, "zh-CN", { numeric: true }));
}
