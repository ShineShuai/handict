// Runs inside the web app's page: relays its requests to the extension and the replies back.
if (!window.__handictRelay) {
  window.__handictRelay = true;
  const { version } = chrome.runtime.getManifest();
  document.documentElement.dataset.handictExtension = version;
  const toPage = (message) =>
    window.postMessage({ type: "handict:reply", ...message }, location.origin);

  window.addEventListener("message", ({ source, origin, data }) => {
    if (source !== window || origin !== location.origin || data?.type !== "handict:request") {
      return;
    }
    const port = chrome.runtime.connect();
    let finished = false;
    port.onMessage.addListener((event) => {
      toPage({ id: data.id, ...event });
      if (event.html || event.error) {
        finished = true;
        port.disconnect();
      }
    });
    port.onDisconnect.addListener(() => {
      if (!finished) toPage({ id: data.id, error: "扩展中断了，请重试", code: "gone" });
    });
    port.postMessage({ char: data.char });
  });
  window.postMessage({ type: "handict:hello", version }, location.origin); // enabled just now
}
