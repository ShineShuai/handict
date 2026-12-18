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

export async function fetchRecord(base, source, char) {
  const reply = await request(base, "fetch", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source, char }),
  });
  const { record, error } = await reply.json().catch(() => ({}));
  if (!record) throw new Error(error ?? `服务器返回 ${reply.status}`);
  return record;
}
