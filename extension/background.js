// The extension's worker: answers the web app's requests, one download at a time.
import { download } from "./download.js";
import { PageError } from "./txcx.js";

let queue = Promise.resolve();

async function answer({ char }, send) {
  try {
    if (!/^\p{Script=Han}$/u.test(char ?? "")) throw new PageError("不是单个汉字", "request");
    send({ html: await download(char, send) });
  } catch (error) {
    send({ error: error.message, code: error.code });
  }
}

chrome.runtime.onConnect.addListener((port) => {
  port.onMessage.addListener((request) => {
    const send = (event) => {
      try { port.postMessage(event); } catch { /* the page is gone */ }
    };
    send({ progress: 0, seconds: 0.2, label: "排队中" });
    queue = queue.then(() => answer(request, send));
  });
});

// Rewrite the User-Agent for requests to zidian.txcx.com.
//
// Dynamic rules persist across browser restarts, so onInstalled (install + update + dev reload).
async function ensureUserAgentRule() {
  await chrome.declarativeNetRequest.updateDynamicRules({
    removeRuleIds: [1],
    addRules: [{
      id: 1,
      priority: 1,
      action: {
        type: "modifyHeaders",
        requestHeaders: [{
          header: "User-Agent",
          operation: "set",
          value: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) " +
                 "AppleWebKit/537.36 (KHTML, like Gecko) " +
                 "Chrome/122.0.0.0 Safari/537.36"
        }]
      },
      condition: {
        urlFilter: "||zidian.txcx.com",
        resourceTypes: ["xmlhttprequest"]
      }
    }]
  });
}

chrome.runtime.onInstalled.addListener(() => {
  ensureUserAgentRule().catch((error) =>
    console.error("declarativeNetRequest 规则安装失败:", error));
});
