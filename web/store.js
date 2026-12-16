// Records live in a folder the user picks, as <folder>/<store>/c/<shard>.json (the layout
// export.py writes). IndexedDB only remembers which folder that is.
const STORES = ["txcx", "open"];
const SHARD_BITS = 8;
const SETTLE_MS = 500; // writers touch many files: report once they pause
const POLL_MS = 2000; // only without a FileSystemObserver

export const canUseFolders = "showDirectoryPicker" in globalThis;

function settings(mode, action) {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open("handict-settings", 1);
    open.onupgradeneeded = () => open.result.createObjectStore("settings");
    open.onerror = () => reject(open.error);
    open.onsuccess = () => {
      const transaction = open.result.transaction("settings", mode);
      const request = action(transaction.objectStore("settings"));
      transaction.oncomplete = () => resolve(request.result);
      transaction.onabort = () => reject(transaction.error);
    };
  });
}
export const savedFolder = () => settings("readonly", (s) => s.get("folder"));
export const rememberFolder = (folder) => settings("readwrite", (s) => s.put(folder, "folder"));

// `ask` shows the browser's prompt, which only works right after a click.
export async function allowed(folder, ask) {
  const options = { mode: "readwrite" };
  if ((await folder.queryPermission(options)) === "granted") return true;
  return ask && (await folder.requestPermission(options)) === "granted";
}

async function shardFolder(folder, store, create) {
  const sub = await folder.getDirectoryHandle(store, { create });
  return sub.getDirectoryHandle("c", { create });
}

// Every record file of every store.
async function* shardFiles(folder) {
  for (const store of STORES) {
    let shards;
    try {
      shards = await shardFolder(folder, store, false);
    } catch (error) {
      if (error.name === "NotFoundError") continue;
      throw error;
    }
    for await (const [name, handle] of shards.entries()) {
      if (name.endsWith(".json")) yield { store, name, handle };
    }
  }
}

export async function readAll(folder) {
  const rows = [];
  for await (const { store, handle } of shardFiles(folder)) {
    const records = Object.values(JSON.parse(await (await handle.getFile()).text()));
    rows.push(...records.filter((r) => r?.char && Array.isArray(r.pinyin))
      .map((record) => ({ ...record, store })));
  }
  return rows;
}

// Differs whenever a record file appears, disappears or is rewritten.
export async function fingerprint(folder) {
  const files = [];
  for await (const { store, name, handle } of shardFiles(folder)) {
    const { lastModified, size } = await handle.getFile();
    files.push(`${store}/${name} ${lastModified} ${size}`);
  }
  return files.sort().join("\n");
}

// Calls `changed` after files in the folder change. Returns a function that stops watching.
export async function watchFolder(folder, changed) {
  let timer;
  const settle = () => {
    clearTimeout(timer);
    timer = setTimeout(changed, SETTLE_MS);
  };
  try {
    const observer = new FileSystemObserver(settle);
    await observer.observe(folder, { recursive: true });
    return () => {
      clearTimeout(timer);
      observer.disconnect();
    };
  } catch { // no observer in this browser, or it can't watch this folder
    const poll = setInterval(changed, POLL_MS);
    return () => clearInterval(poll);
  }
}

const isSample = (record) => record.source?.startsWith("sample") ?? false;
const empty = (value) => value == null || value === ""
  || (typeof value === "object" && !Object.keys(value).length);

// Fields a usable record can't lack: missing, empty or of the wrong type.
function problems({ pinyin, radical, strokes, sections = {}, source }) {
  const core = {
    pinyin: Array.isArray(pinyin) && pinyin.length,
    radical: typeof radical === "string" && radical,
    strokes: Number.isInteger(strokes) && strokes,
  };
  const bad = Object.keys(core).filter((key) => !core[key]);
  if (source === "page" && !Object.values(sections).some(Boolean)) bad.push("sections");
  return bad;
}

// Names of the non-empty fields a newer record may not drop; sections count one by one.
function filled(record) {
  const parts = Object.entries(record.sections ?? {})
    .map(([name, body]) => [`sections.${name}`, body]);
  return [...Object.entries(record), ...parts]
    .filter(([key, value]) => key !== "url" && key !== "source" && !empty(value))
    .map(([key]) => key);
}

// Why `record` must not replace `old`, or null. Mirrors conflict() in export.py.
export function conflict(old, record) {
  const bad = problems(record);
  if (bad.length) return `missing ${bad.join(", ")}`;
  if (!old || isSample(old)) return null;
  if (isSample(record)) return "only a sample";
  if ((record.schema ?? 0) < (old.schema ?? 0)) return "older schema";
  if ((record.fetched_at ?? "") < (old.fetched_at ?? "")) return "older download";
  const kept = new Set(filled(record));
  const lost = filled(old).filter((key) => !kept.has(key)).sort();
  return lost.length ? `would empty ${lost.join(", ")}` : null;
}

// Returns the rows that conflict() held back, as {row, reason}; `force` writes them too.
export async function writeAll(folder, rows, force = false) {
  const skipped = [];
  const files = new Map(); // "store/shard.json" -> rows
  for (const row of rows) {
    const shard = (row.char.codePointAt(0) >> SHARD_BITS).toString(16).toUpperCase();
    const path = `${row.store}/${shard}.json`;
    if (!files.has(path)) files.set(path, []);
    files.get(path).push(row);
  }
  for (const [path, changed] of files) {
    const [store, name] = path.split("/");
    const shards = await shardFolder(folder, store, true);
    const file = await shards.getFileHandle(name, { create: true });
    const text = await (await file.getFile()).text();
    const records = text ? JSON.parse(text) : {}; // a damaged file throws and stays as it is
    for (const row of changed) {
      const { store: _, ...record } = row;
      const reason = conflict(records[record.char], record);
      if (reason && (!force || isSample(record))) skipped.push({ row, reason });
      else records[record.char] = record;
    }
    const lines = Object.keys(records).sort()
      .map((char) => `${JSON.stringify(char)}:${JSON.stringify(records[char])}`);
    const writable = await file.createWritable(); // replaces the file only on close()
    await writable.write(`{\n${lines.join(",\n")}\n}\n`);
    await writable.close();
  }
  return skipped;
}
