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
