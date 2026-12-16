// A saved or copied character page -> record. Browser port of parse.py.
const PAGE_LABELS = {
  繁体: "traditional", 拼音: "pinyin", 注音: "zhuyin", 部首: "radical",
  部外笔画: "radical_extra", 总笔画: "strokes", 五笔: "wubi", 仓颉: "cangjie", 郑码: "zhengma",
  四角: "sijiao", 电码: "telegraph", 区码: "quwei", 规范编号: "tgh", 统一码: "codepoint",
  汉字结构: "structure", 汉字组成: "composition", 五行属性: "wuxing", 吉凶寓意: "jixiong",
  异字体: "variants", 笔顺: "stroke_shapes", 笔顺编号: "stroke_order",
  笔顺读写: "stroke_names", 是否常用: "frequency", 汉字部件构造: "components",
  首尾分解查字: "decomposition",
};
const LABEL_RE = new RegExp(
  `(${Object.keys(PAGE_LABELS).sort((a, b) => b.length - a.length).join("|")})[：:]`, "g");
const HEADING_RE = new RegExp("^[ \\t]*(基本字义|基本词义|词性变化|网络释义|康熙字典|"
  + "说文解字(?:/注解说明)?|音韵参考|方言|.字组词(?:更多)?|英文翻译|常用汉字查询)[ \\t]*$", "mu");
const MD_LINK_RE = /\[([^\]]*)\]\(([^)]*)\)/g;
const BLOCKS = "p,div,li,br,tr,ul,h1,h2,h3,h4,h5,h6";

export const SCHEMA = 1; // record layout version, also in parse.py
const utc = (time) => `${new Date(time).toISOString().slice(0, 19)}Z`;

export const siteUrl = (url) =>
  (url?.startsWith("https://zidian.txcx.com/") ? url : undefined);
const cjk = (text) =>
  [...text].filter((c) => /[\p{Unified_Ideograph}\uF900-\uFAFF]/u.test(c));
const leadingNumber = (text) => (/^\d/.test(text ?? "") ? parseInt(text, 10) : null);
const trimLines = (text) =>
  text.split("\n").map((line) => line.trim()).filter(Boolean).join("\n");

// A DOMParser document is inert: its scripts never run and nothing is loaded.
function extract(html) {
  const doc = new DOMParser().parseFromString(html, "text/html");
  doc.querySelectorAll("script, style").forEach((node) => node.remove());
  for (const node of doc.querySelectorAll(BLOCKS)) {
    node.before("\n");
    node.after("\n");
  }
  doc.querySelectorAll("span").forEach((node) => node.after(" "));
  return {
    text: doc.documentElement.textContent,
    links: [...doc.querySelectorAll("a[href]")]
      .map((a) => [a.getAttribute("href"), a.textContent.trim()]),
    url: doc.querySelector('link[rel="canonical"]')?.getAttribute("href"),
  };
}

function plainText(source) {
  return {
    text: source.replace(MD_LINK_RE, "$1"),
    links: [...source.matchAll(MD_LINK_RE)].map(([, name, href]) => [href, name]),
  };
}

// `time` is when the page was downloaded.
export function parsePage(input, time = Date.now()) {
  const source = input.replace(/\r/g, "");
  const { text, links, url } =
    source.trimStart().startsWith("<") ? extract(source) : plainText(source);
  const [head, ...rest] = text.split(HEADING_RE);
  const marks = [...head.matchAll(LABEL_RE)];
  const record = {};
  marks.forEach((mark, i) => {
    const key = PAGE_LABELS[mark[1]];
    const segment = head.slice(mark.index + mark[0].length, marks[i + 1]?.index).trim();
    let value = segment.split("\n")[0].trim();
    if (key === "traditional" || key === "variants") value = cjk(segment);
    if (key === "frequency") {
      value = segment.replace(/\n\s*.字$/u, "").trim().split(/\s+/).join(" ");
    }
    record[key] ??= value;
  });
  if (!/^[0-9A-F]{4,5}$/.test(record.codepoint ?? "")) return null;

  const sections = {};
  for (let i = 0; i < rest.length; i += 2) {
    sections[rest[i].split("/")[0]] = trimLines(rest[i + 1] ?? "");
  }
  const { 常用汉字查询: _, 英文翻译: english = null, ...body } = sections;
  const isWords = ([name]) => name.includes("字组词");
  const linked = links.filter(([href]) => href.includes("/zuci-ciyu-")).map(([, name]) => name);
  const copied = Object.entries(body).filter(isWords).flatMap(([, v]) => v.split(/\s+/));
  return {
    ...record,
    char: String.fromCodePoint(parseInt(record.codepoint, 16)),
    pinyin: (record.pinyin ?? "").split(/[,，、\s]+/).filter(Boolean),
    radical: record.radical?.replace(/部$/, "") || null,
    wuxing: record.wuxing?.replace(/^属/, "") || null,
    strokes: leadingNumber(record.strokes),
    radical_extra: leadingNumber(record.radical_extra),
    words: linked.length ? linked : copied.filter((word) => word.length > 1),
    sections: Object.fromEntries(Object.entries(body).filter((part) => !isWords(part))),
    english,
    source: "page",
    url: siteUrl(url),
    schema: SCHEMA,
    fetched_at: utc(time),
  };
}
