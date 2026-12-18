import { compile, lookupCandidates } from "./query.js";
import { parsePage, siteUrl } from "./parse.js";
import { dropdown, el, toggles } from "./controls.js";
import { FILTERS, sortValues, valuesOf } from "./filters.js";
import {
  DEFAULT_ADDRESS, extensionPage, extensionVersion, fetchRecord, helperAddress, listSources,
  onExtension, onThisComputer, permission,
} from "./helper.js";
import {
  allowed, canUseFolders, fingerprint, readAll, rememberFolder, savedFolder, watchFolder,
  writeAll,
} from "./store.js";

const SOURCES = { txcx: "通晓页面", open: "开源数据" }; // same names as export.py
const SHORT = { txcx: "通晓", open: "开源" };
const SCOPES = { all: "全部", ...SOURCES };
const LABELS = {
  radical: "部首", strokes: "总笔画", structure: "结构", wuxing: "五行", frequency: "常用度",
  traditional: "繁体", pinyin: "拼音", zhuyin: "注音", radical_extra: "部外笔画",
  wubi: "五笔", cangjie: "仓颉", zhengma: "郑码", sijiao: "四角", telegraph: "电码",
  quwei: "区码", tgh: "规范编号", codepoint: "统一码", composition: "汉字组成",
  jixiong: "吉凶寓意", variants: "异体字", stroke_shapes: "笔顺", stroke_order: "笔顺编号",
  stroke_names: "笔顺读写", components: "部件构造",
  decomposition: "首尾分解", words: "组词", english: "英文", sections: "释义",
};
const FACTS = ["radical", "radical_extra", "strokes", "structure", "wuxing", "jixiong",
  "traditional", "variants"];
const DETAILS = ["composition", "components", "decomposition", "stroke_order", "frequency",
  "wubi", "cangjie", "zhengma", "sijiao", "telegraph", "quwei", "tgh", "level"];
const ORIGINS = { page: "导入的网页", "open data": "开源数据" };
const CHAR_LINKS = new Set(["traditional", "variants"]);
const BATCH = 200;

const $ = (selector) => document.querySelector(selector);
const view = $("#view");
const query = $("#query");
const results = $("#results");
const count = $("#count");
const status = $("#status");
const filters = {};
const data = Object.fromEntries(Object.keys(SOURCES).map((s) => [s, { index: new Map() }]));
let chars = []; // every collected character, fewest strokes first
let hits = []; // characters matching the search
let shown = 0; // how many hits have tiles
let scope = "all";
let folder; // the data folder, once access is granted
let seen; // fingerprint of its record files as last read
let stopWatching;
let syncing = Promise.resolve(); // reloads run one after another
let reloadTimer;
let lastReload = 0;
let watching = 0; // counts calls of follow(), to drop superseded ones
let fetchable = []; // sources that can be downloaded, by the extension or the helper
let helperSources = []; // those the helper (serve.py) offers
let extension = null; // version of the browser extension, when it may serve this page
const providers = new Map(); // source -> "extension" or "helper": who downloads it
let helper; // its base address: "" for this page's own server, undefined for none
const downloading = new Map(); // source + char -> the course of its progress bar
let remembered; // last session's folder, not yet re-allowed
let chosen; // source picked for the open entry

const link = (char) => el("a", { href: `#${char}`, textContent: char });
const hex = (char) => char.codePointAt(0).toString(16).toUpperCase();
const current = () => decodeURIComponent(location.hash.slice(1));
const sourcesOf = (char) => Object.keys(SOURCES).filter((s) => data[s].index.has(char));
// "通晓页面共 N 字" for each store.
const totals = (stores = Object.keys(SOURCES)) =>
  stores.map((s) => `${SOURCES[s]}共 ${data[s].index.size} 字`).join("，");
const segmented = (options, selected, pick) => Object.entries(options).map(([value, label]) =>
  el("button", { ariaPressed: String(value === selected), onclick: () => pick(value) }, label));
const lookup = (char) => el("form",
  { method: "post", action: "https://zidian.txcx.com/", target: "_blank" },
  el("input", { type: "hidden", name: "q", value: char }),
  el("button", {}, `在官网打开“${char}”`));

const REQUIRED = ["pinyin", "radical", "strokes", "structure"];

function issuesOf(record) {
  const issues = REQUIRED.filter((key) => !String(record[key] ?? ""))
    .map((key) => `缺少${LABELS[key]}`);
  const { stroke_order: order, strokes, sections = {} } = record;
  if (order && strokes && order.length !== strokes) issues.push("笔顺编号长度与总笔画不符");
  if (!Object.keys(sections).length) issues.push("没有释义");
  return issues;
}

// Index a stored row, adding the derived fields that searching needs.
function addRow(row) {
  const text = [row.sections?.基本字义, row.english].filter(Boolean).join(" ");
  data[row.store].index.set(row.char, { ...row, url: siteUrl(row.url), text, issues: issuesOf(row) });
}

function sortChars() {
  const strokes = new Map(Object.values(data).flatMap(
    ({ index }) => [...index.values()].map((e) => [e.char, e.strokes ?? 0])));
  chars = [...strokes.keys()].sort(
    (a, b) => strokes.get(a) - strokes.get(b) || a.codePointAt(0) - b.codePointAt(0));
}

/* ---------- result list ---------- */

const sentinel = el("i", { className: "sentinel" });
const observer = new IntersectionObserver(
  ([entry]) => entry.isIntersecting && renderMore(), { root: results, rootMargin: "300px" });

function tile(char) {
  const owners = sourcesOf(char);
  const entry = data[scope === "all" ? owners[0] : scope].index.get(char);
  return el("a", { href: `#${char}`, className: char === current() ? "tile on" : "tile",
    title: owners.map((s) => SOURCES[s]).join("、") },
  el("span", { className: "kai" }, char), el("small", {}, entry.pinyin.join(" ")),
  el("span", { className: "dots" }, ...owners.map((s) => el("i", { className: s }))));
}

function renderMore() {
  if (shown >= hits.length) return;
  sentinel.before(...hits.slice(shown, shown + BATCH).map(tile));
  shown += BATCH;
  observer.unobserve(sentinel); // observing again re-checks visibility
  observer.observe(sentinel);
}

// Offer the site only for characters whose page is not stored yet.
function showMissing() {
  const { chars: missing, initials } =
    lookupCandidates(query.value, data.txcx.index, data.open.index);
  const hint = (text) => el("p", { className: "muted" }, text);
  const nodes = [];
  if (missing.length) {
    const inApp = fetchable.length > 0;
    const buttons = missing.map((char) => el("button", inApp
      ? { type: "button", onclick: () => { location.hash = char; } }
      : { name: "q", value: char }, char));
    nodes.push(hint(inApp ? `未收录（${missing.length}），点字查看并下载：`
      : `官网页面未收录（${missing.length}），点字打开：`), el("form",
      { method: "post", action: "https://zidian.txcx.com/", target: "_blank" }, ...buttons));
  }
  for (const letter of initials) {
    nodes.push(el("a", { target: "_blank",
      href: `https://zidian.txcx.com/hanzi-pinyin-${letter}.html` },
    `在官网按拼音浏览 ${letter.toUpperCase()}`));
  }
  if (nodes.length) nodes.push(hint("打开后按 ⌘A、⌘C，回到本页按 ⌘V"));
  if (initials.length && !data.open.index.size) {
    nodes.push(hint("导入开源数据后可按拼音列出未收录的字"));
  }
  $("#missing").replaceChildren(...nodes);
}

async function search() {
  try {
    const { match } = compile(query.value);
    const wanted = scope === "all" ? Object.keys(SOURCES) : [scope];
    const active = Object.entries(filters)
      .filter(([, control]) => !control.node.hidden && control.picked().length)
      .map(([key, control]) => [key, new Set(control.picked())]);
    const passes = (entry) => entry && match(entry)
      && active.every(([key, picked]) => valuesOf(entry, key).some((v) => picked.has(v)));
    showFiltering(active);
    hits = chars.filter((char) => wanted.some((s) => passes(data[s].index.get(char))));
    count.textContent = `${hits.length} 字`;
    showMissing();
    results.replaceChildren(sentinel);
    results.scrollTo(0, 0);
    shown = 0;
    renderMore();
  } catch (error) {
    count.textContent = error.message;
  }
}

function highlight() {
  for (const node of results.querySelectorAll(".tile")) {
    const on = node.firstChild.textContent === current();
    node.classList.toggle("on", on);
    if (on) node.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
}

/* ---------- entry ---------- */

const pair = (name, ...value) => el("div", {}, el("dt", {}, name), el("dd", {}, ...value));

function pairs(record, keys) {
  return keys.flatMap((key) => {
    const raw = key in FILTERS ? valuesOf(record, key) : [record[key] ?? []].flat();
    const values = raw.filter((value) => value !== "");
    if (!values.length) return [];
    return pair(LABELS[key] ?? FILTERS[key].label,
      ...(CHAR_LINKS.has(key) ? values.map(link) : [values.join(" ")]));
  });
}

function encodings(char) {
  const code = char.codePointAt(0);
  const utf8 = [...new TextEncoder().encode(char)].map((b) => b.toString(16).toUpperCase());
  return [pair("UNICODE", `U+${hex(char)}`), pair("十进制", `${code}`),
    pair("二进制", code.toString(2)), pair("UTF-8", utf8.join(" "))];
}

function lineClass(line) {
  if (line.startsWith("●")) return "head";
  if (line.startsWith("〈")) return "pos";
  if (/^（[一二三四五六七八九十]+）/.test(line)) return "sense";
  return line.includes("——") ? "quote" : "";
}

const prose = (text) => el("div", { className: "prose" },
  ...text.split("\n").map((line) => el("p", { className: lineClass(line) }, line)));
const card = (title, body) => el("section", { className: "card" }, el("h2", {}, title), body);

function strokeList({ stroke_shapes: shapes, stroke_names: names = "" }) {
  return el("ol", { className: "strokes" }, ...[...shapes].map((shape, i) =>
    el("li", {}, el("b", {}, shape), el("small", {}, `${i + 1} ${[...names][i] ?? ""}`))));
}

// Highlight the section being read; keep its button visible in the horizontal layout.
function spy(body, cards, toc) {
  const atEnd = body.scrollTop && body.scrollTop + body.clientHeight >= body.scrollHeight - 2;
  const active = atEnd ? cards.length - 1
    : Math.max(0, cards.findLastIndex((c) => c.offsetTop <= body.scrollTop + 40));
  [...toc.children].forEach((button, i) => button.classList.toggle("on", i === active));
  toc.scrollLeft = toc.children[active].offsetLeft - toc.clientWidth / 2;
}

function entryNode(char, record, owners, source) {
  const [first, ...rest] = Object.entries(record.sections ?? {})
    .filter(([, body]) => body).map(([name, body]) => card(name, prose(body)));
  const cards = [
    first,
    record.words?.length && card("组词", el("div", { className: "chips" },
      ...record.words.map((word) => el("span", {}, word)))),
    record.stroke_shapes && card("笔顺", strokeList(record)),
    ...rest,
    record.english && card("英文翻译", el("p", { lang: "en" }, record.english)),
    card("字形与编码", el("dl", {}, ...pairs(record, DETAILS), ...encodings(char))),
  ].filter(Boolean);
  const body = el("div", { className: "body" }, ...cards,
    el("p", { className: "muted" }, `来源：${ORIGINS[record.source] ?? "样例（节选）"} `,
      record.url ? el("a", { href: record.url, target: "_blank" }, "打开原页面") : ""));
  const toc = el("nav", { className: "toc", ariaLabel: "章节" }, ...cards.map((section) =>
    el("button",
      { onclick: () => body.scrollTo({ top: section.offsetTop - 12, behavior: "smooth" }) },
      section.firstChild.textContent)));
  toc.firstChild.classList.add("on");
  body.onscroll = () => spy(body, cards, toc);
  const arrow = (label, title, delta) => el("button", { title, onclick: () => step(delta) }, label);
  const tabs = segmented(
    Object.fromEntries(owners.map((s) => [s, SOURCES[s]])), source,
    (picked) => { chosen = picked; showEntry(); });
  const hero = el("aside", { className: "hero" },
    el("div", { className: "glyph kai" }, char),
    el("div", { className: "who" },
      el("div", { className: "stepper" },
        arrow("‹", "上一个字", -1),
        el("p", { className: "reading" }, record.pinyin.join(" "),
          el("small", {}, record.zhuyin ?? "")),
        arrow("›", "下一个字", 1)),
      el("div", { className: "segmented", ariaLabel: "词条来源" }, ...tabs),
      el("div", { className: "downloads" }, ...downloads(char))),
    el("dl", {}, ...pairs(record, FACTS)),
    toc);
  return el("article", { className: "entry" }, hero, body);
}

function checkNodes() {
  const names = Object.keys(SOURCES);
  const row = (name, ...cells) =>
    el("tr", {}, el("th", {}, name), ...cells.map((cell) => el("td", {}, cell)));
  const filled = (s, key) =>
    [...data[s].index.values()].filter((entry) => String(entry[key] ?? "")).length;
  const coverage = Object.keys(LABELS).map((key) => row(
    LABELS[key], ...names.map((s) => `${filled(s, key)} / ${data[s].index.size}`)));
  const issues = names.flatMap((s) => [...data[s].index.values()]
    .filter((entry) => entry.issues.length)
    .map((entry) => row(link(entry.char), SOURCES[s], entry.issues.join("，"))));
  return [
    card("字段覆盖率", el("table", {}, row("字段", ...Object.values(SOURCES)), ...coverage)),
    card(`有问题的记录：${issues.length}`, el("table", {}, ...issues.slice(0, BATCH))),
  ];
}

function folderPrompt() {
  if (folder) return el("p", { className: "muted" }, `数据文件夹：${folder.name}`);
  if (!canUseFolders) {
    return el("p", {}, "此浏览器不能读写本地文件夹，请用桌面版 Chrome 或 Edge。");
  }
  return el("p", {}, remembered
    ? el("button", { onclick: reconnect }, `连接文件夹“${remembered.name}”`)
    : el("button", { onclick: pick }, "选择数据文件夹"));
}

const homeNodes = () => [el("div", { className: "home" },
  el("div", { className: "glyph kai" }, "字"),
  el("p", {}, "从左侧点一个字，或在上方搜索。"),
  el("p", { className: "muted" }, "组合查询：五行:火 笔画:5-8 部首:氵 义:明亮"),
  el("p", { className: "muted" }, "按 / 搜索，\\ 收起字表；在搜索框或字表中按 ↑↓ 切换字"),
  folderPrompt(),
  el("a", { href: "#check" }, "校验数据"))];

const page = (...nodes) => el("div", { className: "page" }, ...nodes);

/* ---------- download through serve.py ---------- */

// localStorage may be unavailable, as in some private windows.
function readSetting(key) {
  try { return localStorage.getItem(key); } catch { return null; }
}

function saveSetting(key, value) { // null removes
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch { /* private mode */ }
}

// every project on a github.io account shares one storage, hence the prefix
const HELPER_KEY = "handict-helper";

async function probe(base) {
  const sources = await listSources(base);
  helper = base;
  helperSources = sources.filter((s) => s in SOURCES);
}

// The extension is preferred for txcx: it works with the browser's own session.
function updateFetchable() {
  providers.clear();
  helperSources.forEach((source) => providers.set(source, "helper"));
  if (extension) providers.set("txcx", "extension");
  fetchable = [...providers.keys()];
}

function foundExtension(version) {
  extension = version;
  updateFetchable();
  showHelper();
  showDownloads();
}

// This page's own server (serve.py); else, as on GitHub Pages, the one set in the settings.
// `ask` is true after a click, the only time the browser may prompt for access.
async function findHelper(ask = false) {
  [helper, helperSources] = [undefined, []];
  await probe("").catch(() => {}); // GitHub Pages and plain web servers have no api/
  const saved = readSetting(HELPER_KEY);
  if (helper === undefined && saved
      && (ask || onThisComputer() || await permission() === "granted")) {
    await probe(saved).catch(() => {});
  }
  updateFetchable();
  await showHelper();
}

async function helperState() {
  if (helper === "") return "本页由 serve.py 提供，可直接下载。";
  if (helper) return `已连接：可下载到${helperSources.map((s) => SOURCES[s]).join("、")}。`;
  if (!readSetting(HELPER_KEY)) return "未启用。";
  const state = onThisComputer() ? "granted" : await permission();
  if (state === "denied") {
    return "浏览器阻止了本页访问本机应用：点地址栏左侧图标，在网站设置里改为允许。";
  }
  if (state === "prompt") return "点“连接”，并在浏览器的提示里选择允许。";
  return "连不上：请确认已按下面的命令运行 serve.py。";
}

// The command that lets serve.py answer this page at the address typed in.
function helperCommand() {
  const typed = $("#helper-address").value.trim() || DEFAULT_ADDRESS;
  const port = new URL(helperAddress(typed) ?? DEFAULT_ADDRESS).port || "80";
  const flag = port === "8000" ? "" : ` --port ${port}`;
  return `python3 serve.py --allow-origin ${location.origin}${flag}`;
}

async function showHelper() {
  $("#helper-config").hidden = helper === "";
  $("#helper-address").value = readSetting(HELPER_KEY) ?? "";
  $("#helper-command").textContent = helperCommand();
  $("#helper-copy").textContent = "复制";
  $("#ext-status").textContent = extension
    ? `已连接（扩展 v${extension}）：通晓页面由扩展下载。`
    : "没检测到。装好扩展后，在本页点工具栏里的扩展图标，选“在此站点启用”。";
  $("#helper-status").textContent = await helperState();
}

// Download buttons and the list of missing characters depend on the helper.
async function showDownloads() {
  await search();
  await showEntry();
}

// Look again, as serve.py may have been started or stopped meanwhile.
async function recheckHelper() {
  const before = helper;
  await findHelper();
  if (helper !== before) await showDownloads();
}

function setupHelper() {
  const address = $("#helper-address");
  address.oninput = () => { $("#helper-command").textContent = helperCommand(); };
  address.onkeydown = (event) => {
    if (event.key !== "Enter") return;
    event.preventDefault(); // the dialog's form would close
    $("#helper-connect").click();
  };
  $("#helper-copy").onclick = async () => {
    await navigator.clipboard.writeText(helperCommand());
    $("#helper-copy").textContent = "已复制";
  };
  $("#helper-connect").onclick = async () => {
    const base = helperAddress(address.value.trim() || DEFAULT_ADDRESS);
    if (!base) {
      $("#helper-status").textContent = "请填本机地址，如 http://localhost:8000，或只填端口号。";
      return;
    }
    saveSetting(HELPER_KEY, base);
    $("#helper-status").textContent = "连接中…浏览器询问是否允许访问本机应用时，请点允许。";
    await findHelper(true);
    await showDownloads();
  };
  $("#helper-forget").onclick = async () => {
    saveSetting(HELPER_KEY, null);
    await findHelper();
    await showDownloads();
  };
}

const lacks = (source, char) => {
  const entry = data[source].index.get(char);
  return !entry || Boolean(entry.source?.startsWith("sample"));
};

// The progress bar is the button's background. The server says where the bar should be and
// in how many seconds; CSS does the moving. The course is kept, so a redrawn button carries on.
function barAt({ from, to, seconds, since }) {
  const elapsed = (Date.now() - since) / 1000;
  return from + (to - from) * (seconds ? Math.min(1, elapsed / seconds) : 1);
}

function paintBar(button, course) {
  const left = Math.max(0, course.seconds - (Date.now() - course.since) / 1000);
  button.style.transition = "none";
  button.style.setProperty("--progress", barAt(course));
  button.getBoundingClientRect(); // lets the start apply before the move begins
  button.style.transition = `--progress ${left}s linear`;
  button.style.setProperty("--progress", course.to);
  button.textContent = `${course.label}（${SHORT[course.source]}）`;
}

function moveBar(key, source, to, seconds, label) {
  const before = downloading.get(key);
  const course = {
    source, to, seconds, label, since: Date.now(), from: before ? barAt(before) : 0,
  };
  downloading.set(key, course);
  document.querySelectorAll("[data-download]").forEach((button) => {
    if (button.dataset.download === key) paintBar(button, course);
  });
}

function downloads(char) {
  return fetchable.filter((s) => folder && lacks(s, char)).map((source) => {
    const key = source + char;
    const course = downloading.get(key);
    const title = source === "open" ? "首次使用要先下载开源数据包，可能需几分钟" : "";
    const button = el("button", {
      disabled: Boolean(course), title, className: course ? "busy" : "",
      onclick: () => download(source, char),
    }, `⤓ 下载到${SOURCES[source]}`);
    button.dataset.download = key;
    if (course) {
      button.style.setProperty("--progress", barAt(course));
      requestAnimationFrame(() => paintBar(button, course)); // once it is on the page
    }
    return button;
  });
}

// The extension hands over the page's text, which this page reads like an imported page.
async function recordOf(source, char, onProgress) {
  if (providers.get(source) !== "extension") return fetchRecord(helper, source, char, onProgress);
  const record = parsePage(await extensionPage(char, onProgress));
  if (record?.char !== char) throw new Error("下载到的不是这个字的页面");
  return record;
}

async function download(source, char) {
  const key = source + char;
  moveBar(key, source, 0, 0, "排队中");
  await showEntry();
  let stored = false;
  try {
    const record = await recordOf(source, char,
      (event) => moveBar(key, source, event.progress, event.seconds, event.label));
    moveBar(key, source, 1, 0.15, "保存中");
    if (current() === char) chosen = source;
    await store([record], false); // false: stay put if the user has moved on
    stored = true;
  } catch (error) {
    const reason = error instanceof TypeError
      ? "连不上下载助手，请确认 serve.py 还在运行" : error.message;
    status.textContent = `没能下载“${char}”：${reason}`;
  }
  downloading.delete(key);
  if (!stored && current() === char) await showEntry(); // a failed download gets its button back
}

function missingNodes(char) {
  const offline = el("p", { className: "muted" },
    "想在这里一键下载缺少的字？见“⚙ 设置 → 下载助手”。");
  return [el("p", {}, `“${char}”还没有收录。`),
    el("div", { className: "downloads" }, ...downloads(char)), lookup(char),
    ...(fetchable.length ? [] : [offline])];
}

async function showEntry() {
  const char = current();
  highlight();
  try {
    let node;
    if (!char || !folder) node = page(...homeNodes());
    else if (char === "check") node = page(...checkNodes());
    else {
      const owners = sourcesOf(char);
      const source = owners.includes(chosen) ? chosen : owners[0];
      if (!source) node = page(...missingNodes(char));
      else {
        const record = data[source].index.get(char);
        node = entryNode(char, record, owners, source);
      }
    }
    view.replaceChildren(node);
  } catch (error) {
    view.textContent = error.message;
  }
}

/* ---------- list pane ---------- */

const toggle = $("#toggle");

function setList(open) {
  document.body.classList.toggle("nolist", !open);
  toggle.ariaExpanded = String(open);
  try { localStorage.setItem("list", open ? "open" : "closed"); } catch { /* private mode */ }
}

function step(delta) {
  if (!hits.length) return;
  const at = Math.max(0, Math.min(hits.length - 1, hits.indexOf(current()) + delta));
  while (at >= shown) renderMore();
  location.hash = hits[at];
}

toggle.onclick = () => setList(document.body.classList.contains("nolist"));
let saved;
try { saved = localStorage.getItem("list"); } catch { /* private mode */ }
setList(saved !== "closed");

/* ---------- import, keyboard, start ---------- */

// Pages the user saved or copied from their own browser; imports are txcx data.
const keep = $("#keep");
try { keep.checked = localStorage.getItem("keep") !== "no"; } catch { /* private mode */ }
keep.onchange = () => {
  try { localStorage.setItem("keep", keep.checked ? "yes" : "no"); } catch { /* ignore */ }
};

// A .json file holds one record or {char: record}, as export.py writes; else it is a page.
async function readRecords(content) {
  const source = typeof content === "string" ? content : await content.text();
  if (!content.name?.endsWith(".json")) {
    return [parsePage(source, content.lastModified)].filter(Boolean);
  }
  const parsed = JSON.parse(source);
  return (parsed.char ? [parsed] : Object.values(parsed))
    .filter((r) => r?.char && Array.isArray(r.pinyin))
    .map((r) => ({ ...r, url: siteUrl(r.url) }));
}

async function importPages(contents) {
  const records = [];
  const failed = [];
  for (const [i, content] of contents.entries()) {
    status.textContent = `读取中 ${i + 1}/${contents.length}…`;
    const found = await readRecords(content).catch(() => []);
    if (found.length) records.push(...found);
    else failed.push(content.name ?? "剪贴板内容");
  }
  status.textContent = failed.length ? `没认出：${failed.join("、")}` : "";
  if (!records.length) return;
  if (!keep.checked) preview(records[0]);
  else await store(records);
}

// Render a page without storing it.
function preview(record) {
  const article = entryNode(record.char, record, [], null);
  article.querySelector(".body").prepend(el("p", { className: "notice" }, "预览中，尚未存入",
    el("button", { onclick: () => store([record]) }, "存入字典")));
  view.replaceChildren(article);
}

async function store(records, follow = true) {
  if (!folder) {
    preview(records[0]);
    status.textContent = "未存入：请先在设置里选择数据文件夹";
    return;
  }
  const rows = records.map(
    (r) => ({ ...r, store: r.source === "open data" ? "open" : "txcx" }));
  let skipped;
  try {
    skipped = await writeAll(folder, rows);
    const list = skipped.slice(0, 10).map((s) => `${s.row.char}：${s.reason}`).join("\n");
    if (skipped.length
        && confirm(`${skipped.length} 字缺字段或不如已存记录：\n${list}\n\n仍要写入吗？`)) {
      skipped = await writeAll(folder, skipped.map((s) => s.row), true);
    }
  } catch (error) {
    status.textContent = `没能写入文件夹：${error.message}`;
    return;
  }
  const held = new Set(skipped.map((s) => s.row));
  const written = rows.filter((row) => !held.has(row));
  if (!written.length) {
    status.textContent = `未写入：${skipped[0].row.char}（${skipped[0].reason}）`;
    return;
  }
  written.forEach(addRow);
  sortChars();
  buildFilters();
  await search();
  const failed = status.textContent.startsWith("没认出") ? `；${status.textContent}` : "";
  const stores = [...new Set(written.map((row) => row.store))];
  status.textContent = `已存入 ${written.length} 字，${totals(stores)}${failed}`;
  const last = written.at(-1).char;
  if (current() === last) await showEntry();
  else if (follow) location.hash = last;
}

status.onclick = () => { status.textContent = ""; };
$("#file").onchange = (event) => {
  $("#settings").close();
  importPages([...event.target.files]);
  event.target.value = ""; // allow picking the same file again
};
document.addEventListener("paste", (event) => {
  const clip = event.clipboardData;
  const page = clip.getData("text/html") || clip.getData("text/plain");
  if (!page.includes("统一码")) return; // an ordinary paste into the search box
  event.preventDefault();
  importPages([page]);
});
document.addEventListener("dragover", (event) => {
  event.preventDefault();
  document.body.classList.add("dragging");
});
document.addEventListener("dragleave", (event) => {
  if (!event.relatedTarget) document.body.classList.remove("dragging");
});
document.addEventListener("drop", (event) => {
  event.preventDefault();
  document.body.classList.remove("dragging");
  if (event.dataTransfer.files.length) importPages([...event.dataTransfer.files]);
});

document.addEventListener("keydown", (event) => {
  if ($("#settings").open) return;
  const typing = event.target.closest("input, select");
  if (event.key === "/" && !typing) {
    event.preventDefault();
    setList(true);
    query.focus();
    return;
  }
  if (event.code === "Backslash" && !typing && !event.metaKey && !event.ctrlKey) {
    event.preventDefault();
    toggle.click();
    return;
  }
  const inList = event.target === query || results.contains(event.target);
  if (!inList || event.isComposing) return;
  if (!hits.length) { // Enter on a character that isn't collected shows it
    const typed = query.value.trim();
    if (event.key === "Enter" && /^\p{Script=Han}$/u.test(typed)) location.hash = typed;
    return;
  }
  const delta = { ArrowDown: 1, ArrowUp: -1 }[event.key];
  if (delta) {
    event.preventDefault();
    step(delta);
  } else if (event.key === "Enter" && event.target === query) {
    const typed = query.value.trim();
    location.hash = hits.includes(typed) ? typed : hits[0];
  }
});

function renderScope() {
  $("#scope").replaceChildren(...segmented(SCOPES, scope, (picked) => {
    scope = picked;
    chosen = picked === "all" ? undefined : picked;
    renderScope();
    buildFilters();
    search();
    showEntry();
  }));
}

const notes = el("p", { className: "muted note" });

function createFilters() {
  for (const [key, { label, multiple, wide }] of Object.entries(FILTERS)) {
    filters[key] = (multiple ? toggles : dropdown)(label, search);
    if (wide) filters[key].node.className = "wide";
  }
  const controls = Object.values(filters);
  const clear = () => {
    controls.forEach((control) => control.clear());
    search();
  };
  $("#filters").replaceChildren(...controls.map((control) => control.node),
    el("button", { onclick: clear }, "清除"), notes);
}

// Offer the selected source's values and hide a filter it has none for.
function buildFilters() {
  const wanted = scope === "all" ? Object.keys(SOURCES) : [scope];
  const stocked = wanted.filter((s) => data[s].index.size);
  for (const [key, control] of Object.entries(filters)) {
    const found = stocked.map((s) =>
      [s, [...data[s].index.values()].flatMap((entry) => valuesOf(entry, key))]);
    const values = new Set(found.flatMap(([, list]) => list));
    const owners = found.filter(([, list]) => list.length).map(([s]) => SHORT[s]);
    const { label, names } = FILTERS[key];
    control.node.hidden = !values.size;
    const title = owners.length < stocked.length ? `${label}（仅${owners.join("、")}）` : label;
    control.picked().forEach((v) => values.add(v)); // remembered, though ignored while hidden
    control.offer(sortValues(key, values), title, (v) => names?.[v] ?? v);
  }
}

// How many filters apply, and what the chosen 常用度 and 字级 mean.
function showFiltering(active) {
  $("#filter-title").textContent = active.length ? `筛选（${active.length}）` : "筛选";
  notes.textContent = active.flatMap(([key, picked]) => [...picked]
    .filter((v) => FILTERS[key].notes?.[v])
    .map((v) => `${v}：${FILTERS[key].notes[v]}`)).join("；");
}

// The fingerprint is taken first, so a write during the read counts as another change.
async function read(handle) {
  return { stamp: await fingerprint(handle), rows: await readAll(handle) };
}

function load(handle, { stamp, rows }) {
  Object.values(data).forEach(({ index }) => index.clear());
  rows.forEach(addRow);
  folder = handle;
  seen = stamp;
  $("#folder-name").textContent = handle.name;
  showCounts();
}

function showCounts() {
  $("#counts").replaceChildren(...Object.entries(SOURCES).map(
    ([s, name]) => pair(name, `${data[s].index.size} 字`)));
}

async function connect(handle) {
  try {
    load(handle, await read(handle));
  } catch (error) {
    status.textContent = `读不了文件夹“${handle.name}”：${error.message}`;
    return;
  }
  await refresh();
  await follow();
}

// Show what another program (fetch.py, export.py) or tab has written, keeping the list
// position, a preview and an unchanged entry as they are. True if anything was reloaded.
async function sync() {
  const handle = folder;
  try {
    if (await fingerprint(handle) === seen) return false;
    lastReload = Date.now();
    const found = await read(handle);
    if (handle !== folder) return; // another folder was picked meanwhile
    const entry = () => JSON.stringify(
      sourcesOf(current()).map((s) => data[s].index.get(current())));
    const [before, had, rendered] = [entry(), totals(), shown];
    const { scrollTop, scrollLeft } = results;
    load(handle, found);
    sortChars();
    buildFilters();
    await search();
    while (shown < Math.min(rendered, hits.length)) renderMore();
    const previewing = view.querySelector(".notice");
    if (!previewing && (current() === "check" || entry() !== before)) await showEntry();
    results.scrollTo(scrollLeft, scrollTop);
    if (totals() !== had) status.textContent = `数据已更新：${totals()}`;
    return true;
  } catch (error) {
    console.warn(error); // e.g. a file replaced mid-read: that write triggers another round
    return false;
  }
}

// Reload at most once per chosen interval (seconds, or "off").
function scheduleSync() {
  if (reloadTimer || reload.value === "off") return;
  const wait = lastReload + 1000 * Number(reload.value) - Date.now();
  reloadTimer = setTimeout(() => {
    reloadTimer = undefined;
    syncing = syncing.then(sync);
  }, Math.max(0, wait));
}

// Start or stop watching the folder, as the setting says; "off" costs no CPU at all.
async function follow() {
  const round = ++watching;
  stopWatching?.();
  clearTimeout(reloadTimer);
  stopWatching = reloadTimer = undefined;
  if (!folder || reload.value === "off") return;
  const stop = await watchFolder(folder, scheduleSync);
  if (round !== watching) {
    stop(); // superseded meanwhile
    return;
  }
  stopWatching = stop;
  scheduleSync(); // for anything written meanwhile
}

async function pick() {
  try {
    const handle = await showDirectoryPicker({ id: "handict", mode: "readwrite" });
    await rememberFolder(handle).catch(() => {}); // only costs re-picking next time
    await connect(handle);
  } catch (error) {
    if (error.name !== "AbortError") status.textContent = `打不开文件夹：${error.message}`;
  }
}

async function reconnect() {
  if (await allowed(remembered, true)) await connect(remembered);
}

async function refresh() {
  sortChars();
  buildFilters();
  await search();
  await showEntry();
}

$("#open-settings").onclick = () => {
  showCounts();
  showHelper();
  $("#settings").showModal();
  recheckHelper();
};
const reload = $("#reload");
try { reload.value = localStorage.getItem("reload") ?? "0"; } catch { /* private mode */ }
if (!reload.value) reload.value = "0"; // a stored choice that is no longer offered
reload.onchange = () => {
  try { localStorage.setItem("reload", reload.value); } catch { /* private mode */ }
  follow();
};
$("#refresh").onclick = async () => {
  $("#settings").close();
  if (!folder) return;
  const changed = await (syncing = syncing.then(sync));
  status.textContent = changed ? `已刷新：${totals()}` : "已是最新";
};
$("#pick").onclick = pick;
$("#pick").disabled = !canUseFolders;
renderScope();
createFilters();
query.oninput = () => { setList(true); search(); }; // results must be visible
window.onhashchange = showEntry;
document.addEventListener("visibilitychange", () => {
  if (document.hidden) return;
  if (folder) scheduleSync(); // in case a change event was missed
  if (helper === undefined && readSetting(HELPER_KEY)) recheckHelper();
});
setupHelper();
extension = extensionVersion();
onExtension(foundExtension);
await findHelper();
if (canUseFolders) remembered = await savedFolder().catch(() => undefined);
if (remembered && await allowed(remembered, false)) await connect(remembered);
else await refresh();
