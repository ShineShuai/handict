// Which web pages may use the extension. Each gets the relay script, and its permission.
// The match pattern has no port: one pattern covers every port of a host.
export const patternOf = (url) => {
  const { protocol, hostname } = new URL(url);
  return `${protocol}//${hostname}/*`;
};

const idOf = (pattern) => `handict:${pattern}`;

export async function enabledSites() {
  return (await chrome.storage.local.get({ sites: [] })).sites;
}

export async function enable(url, tabId) {
  const pattern = patternOf(url);
  if (!await chrome.permissions.request({ origins: [pattern] })) return false;
  const known = await chrome.scripting.getRegisteredContentScripts({ ids: [idOf(pattern)] });
  if (!known.length) {
    await chrome.scripting.registerContentScripts([{
      id: idOf(pattern), matches: [pattern], js: ["content.js"], runAt: "document_start",
      persistAcrossSessions: true,
    }]);
  }
  if (tabId !== undefined) { // the open page needs no reload
    await chrome.scripting.executeScript({ target: { tabId }, files: ["content.js"] });
  }
  const sites = await enabledSites();
  await chrome.storage.local.set({ sites: [...new Set([...sites, pattern])] });
  return true;
}

export async function disable(pattern) {
  await chrome.scripting.unregisterContentScripts({ ids: [idOf(pattern)] }).catch(() => {});
  await chrome.permissions.remove({ origins: [pattern] });
  const sites = await enabledSites();
  await chrome.storage.local.set({ sites: sites.filter((site) => site !== pattern) });
}
