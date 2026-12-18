// The download helper, serve.py: this page's own server, or one on this computer.

export const DEFAULT_ADDRESS = "http://localhost:8000";
const LOCAL_HOSTS = ["localhost", "127.0.0.1"];

// "8000" or an address on this computer -> "http://localhost:8000"; null for anything else.
export function helperAddress(text) {
  const value = /^\d+$/.test(text) ? `localhost:${text}` : text;
  try {
    const { protocol, hostname, origin } =
      new URL(value.includes("://") ? value : `http://${value}`);
    return protocol === "http:" && LOCAL_HOSTS.includes(hostname) ? origin : null;
  } catch {
    return null;
  }
}

export const onThisComputer = () => LOCAL_HOSTS.includes(location.hostname);

// Chrome asks the user before a hosted page may reach this computer.
export async function permission() {
  try {
    return (await navigator.permissions.query({ name: "loopback-network" })).state;
  } catch {
    return "prompt"; // a browser without that name: the request itself asks
  }
}

// `base` is "" for the page's own server.
const request = (base, path, options = {}) => (base
  ? fetch(`${base}/api/${path}`, { ...options, targetAddressSpace: "loopback" })
  : fetch(`api/${path}`, options));

export async function listSources(base) {
  const reply = await request(base, "sources");
  if (!reply.ok) throw new Error(`服务器返回 ${reply.status}`);
  return (await reply.json()).sources;
}

// The reply is one JSON object per line: {progress, seconds, label}..., then {record} or {error}.
// onProgress gets each progress object while the download runs.
export async function fetchRecord(base, source, char, onProgress = () => {}) {
  const reply = await request(base, "fetch", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source, char }),
  });
  let record;
  let error;
  const handle = (line) => {
    let event;
    try { event = JSON.parse(line); } catch { return; } // not ours, e.g. an HTML error page
    if (event.progress !== undefined) onProgress(event);
    record ??= event.record;
    error ??= event.error;
  };
  const reader = reply.body.getReader();
  const decoder = new TextDecoder();
  let rest = "";
  for (;;) {
    const { done, value } = await reader.read();
    rest += decoder.decode(value, { stream: !done });
    const lines = rest.split("\n");
    rest = lines.pop();
    lines.filter(Boolean).forEach(handle);
    if (done) break;
  }
  if (rest.trim()) handle(rest);
  if (!record) throw new Error(error ?? `服务器返回 ${reply.status}`);
  return record;
}
