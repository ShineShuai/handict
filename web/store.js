// Records live in a folder the user picks, as <folder>/<store>/c/<shard>.json (the layout
// export.py writes). IndexedDB only remembers which folder that is.
const STORES = ["txcx", "open"];
const SHARD_BITS = 8;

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

export async function readAll(folder) {
  const rows = [];
  for (const store of STORES) {
    let shards;
    try {
      shards = await shardFolder(folder, store, false);
    } catch (error) {
      if (error.name === "NotFoundError") continue;
      throw error;
    }
    for await (const [name, handle] of shards.entries()) {
      if (!name.endsWith(".json")) continue;
      const records = Object.values(JSON.parse(await (await handle.getFile()).text()));
      rows.push(...records.filter((r) => r?.char && Array.isArray(r.pinyin))
        .map((record) => ({ ...record, store })));
    }
  }
  return rows;
}

export async function writeAll(folder, rows) {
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
    for (const { store: _, ...record } of changed) records[record.char] = record;
    const lines = Object.keys(records).sort()
      .map((char) => `${JSON.stringify(char)}:${JSON.stringify(records[char])}`);
    const writable = await file.createWritable(); // replaces the file only on close()
    await writable.write(`{\n${lines.join(",\n")}\n}\n`);
    await writable.close();
  }
}
