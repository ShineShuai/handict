import { disable, enable, enabledSites, patternOf } from "./sites.js";

const $ = (id) => document.getElementById(id);
const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
let pattern = null;
try {
  if (/^https?:$/.test(new URL(tab.url).protocol)) pattern = patternOf(tab.url);
} catch { /* no usable page */ }

async function show() {
  const sites = await enabledSites();
  const on = sites.includes(pattern);
  $("here").textContent = pattern
    ? `当前网页：${new URL(tab.url).host}${on ? "（已启用）" : ""}`
    : "请在汉字字典网页上点本图标。";
  $("toggle").hidden = !pattern;
  $("toggle").textContent = on ? "在此站点停用" : "在此站点启用";
  $("toggle").onclick = async () => {
    if (on) await disable(pattern);
    else if (!await enable(tab.url, tab.id)) $("message").textContent = "没有获得权限。";
    await show();
  };
  $("sites").replaceChildren(...sites.map((site) => {
    const remove = Object.assign(document.createElement("button"), { textContent: "移除" });
    remove.onclick = async () => {
      await disable(site);
      await show();
    };
    const item = document.createElement("li");
    item.append(site.replace(/\/\*$/, ""), remove);
    return item;
  }));
}

await show();
