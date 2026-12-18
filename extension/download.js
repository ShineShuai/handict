// One download: the pause, the page, and the events the web app draws its progress bar from.
// The events are those of serve.py: {progress, seconds, label} = "be at `progress` in `seconds`".
import { DELAY, END, randomDelay } from "./pacing.js";
import { getPage } from "./txcx.js";

// Waits in steps under 10 s, with a ping each, so the service worker is not stopped meanwhile.
async function pause(seconds, send, sleep) {
  for (let left = seconds; left > 0; left -= 10) {
    await sleep(Math.min(left, 10) * 1000);
    send({ ping: true });
  }
}

export async function download(char, send, deps = {}) {
  const {
    storage = chrome.storage.session, // survives the worker being stopped and restarted
    sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
    now = Date.now, random = Math.random, page = getPage,
  } = deps;
  const state = await storage.get({ nextRequest: 0, requestSeconds: 2 });
  const wait = Math.max(0, (state.nextRequest - now()) / 1000);
  const start = wait / (wait + state.requestSeconds);
  if (wait) {
    send({ progress: start, seconds: wait, label: "等待间隔" });
    await pause(wait, send, sleep);
  }
  send({ progress: END, seconds: state.requestSeconds, label: "下载中" }); // a guess
  const began = now();
  let html;
  try {
    html = await page(char, (fraction) => send({
      progress: start + (END - start) * fraction, seconds: 0.3, label: "下载中",
    }));
  } finally {
    const next = now() + 1000 * randomDelay(...DELAY, random);
    await storage.set({ nextRequest: next, requestSeconds: state.requestSeconds });
  }
  await storage.set({ requestSeconds: (state.requestSeconds + (now() - began) / 1000) / 2 });
  return html;
}
