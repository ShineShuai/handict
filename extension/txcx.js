// Getting a character's page from txcx the way the site's own search form does. If the site
// changes, or the library you use for it builds the address differently, only this file changes.
export const SITE = "https://zidian.txcx.com/";
const CHARACTER_PAGE = /hanzi-xi\w{4}\.html/;

export class PageError extends Error {
  constructor(message, code) {
    super(message);
    this.code = code;
  }
}

const isCharacterPage = (html) => html.includes("统一码");

// The body as text. onBytes(fraction) is called when the size is known up front.
async function read(response, onBytes) {
  if (response.status === 404) throw new PageError("官网没有这个字", "missing");
  if (!response.ok) throw new PageError(`官网返回 ${response.status}`, "http");
  // a compressed body is longer than Content-Length says, so its size means nothing
  const total = response.headers.has("content-encoding")
    ? 0 : Number(response.headers.get("content-length")) || 0;
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let text = "";
  let received = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    received += value.length;
    text += decoder.decode(value, { stream: true });
    if (total) onBytes(Math.min(1, received / total));
  }
  return text + decoder.decode();
}

export async function getPage(char, onBytes = () => {}, site = SITE) {
  const options = { credentials: "include" }; // the browser's own session, e.g. a passed check
  let html = await read(await fetch(site, {
    ...options, method: "POST", body: new URLSearchParams({ q: char }),
  }), onBytes);
  const link = html.match(CHARACTER_PAGE)?.[0];
  if (!isCharacterPage(html) && link) { // a list of results: take the first character page
    html = await read(await fetch(site + link, options), onBytes);
  }
  if (isCharacterPage(html)) return html;
  if (html.includes("安全验证")) {
    throw new PageError(
      "官网要求安全验证：先在这个浏览器里打开 zidian.txcx.com，通过后再重试", "verify");
  }
  throw new PageError("下载到的不是字页（官网可能改版了）", "layout");
}
