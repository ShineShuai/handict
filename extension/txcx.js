// Getting a character's page from txcx the way the site's own search form does.
// If the site changes, or the library you use for it builds the address
// differently, only this file changes.
//
// Preserved API:
//   SITE                           search form root
//   PageError                      error with .code ∈ {"missing","http","layout","challenge"}
//   getPage(char, onBytes?, site?)  -> article HTML (string)
//
// Exported for testing / instrumentation:
//   js32Hash(s)
//   solvePow(start, seed, salt, difficulty, limit?)
//   parseChallenge(html)

export const SITE = "https://zidian.txcx.com/";
const CHARACTER_PAGE = /hanzi-xi\w{4}\.html/;
const CHALLENGE_URL = "/api/as-challenge";

export class PageError extends Error {
  constructor(message, code) {
    super(message);
    this.code = code;
  }
}

const isCharacterPage = (html) => html.includes("统一码");
const isChallengePage = (html) =>
  html.includes("as-challenge") && html.includes("ts_orig=");

// ---------- PoW core (mirrors the inline <script> of the challenge page) ----------

export function js32Hash(s) {
  let h = 0;
  for (let i = 0; i < s.length; i++) {
    h = ((h << 5) - h) + s.charCodeAt(i);
    h = h | 0;                        // signed 32-bit, like `h |= 0` in the page
  }
  return h;
}

export function solvePow(start, seed, salt, difficulty, limit = 500000) {
  for (let n = start; n < limit; n++) {
    if (Math.abs(js32Hash(`${n}_${seed}_${salt}`)) % 10000 < difficulty) {
      return n;
    }
  }
  return null;
}

export function parseChallenge(html) {
  const p = {};

  // Combined trio:  var <int>, "<64hex>", <int>
  let m = html.match(
    /var\s+\w+\s*=\s*(\d+)\s*,\s*\w+\s*=\s*"([0-9a-f]{64})"\s*,\s*\w+\s*=\s*(\d+)/
  );
  if (m) {
    p.start = parseInt(m[1], 10);
    p.seed = m[2];
    p.difficulty = parseInt(m[3], 10);
  } else {
    // Fallback: three separate matches (survives re-indentation / minification)
    const m1 = html.match(/var\s+\w+\s*=\s*(\d+)\s*,\s*\w+\s*=\s*"[0-9a-f]{64}"/);
    const m2 = html.match(/"([0-9a-f]{64})"/);
    const m3 = html.match(/"[0-9a-f]{64}"\s*,\s*\w+\s*=\s*(\d+)/);
    if (m1) p.start = parseInt(m1[1], 10);
    if (m2) p.seed = m2[1];
    if (m3) p.difficulty = parseInt(m3[1], 10);
  }

  m = html.match(/ts_orig=(\d+)/);
  if (m) p.ts_orig = parseInt(m[1], 10);

  m = html.match(/\bts=(\d+)&nonce=/);
  if (m) p.ts = parseInt(m[1], 10);

  // Salt: the string literal '_<hex>'. Match the literal (not the "+ '_' +"
  // concatenation) — minified HTML has no spaces around '+'.
  m = html.match(/['"]_([0-9a-fA-F]+)['"]/);
  if (m) p.salt = m[1];

  return p;
}

async function solveChallenge(html, site) {
  const p = parseChallenge(html);
  const needed = ["start", "seed", "difficulty", "ts_orig", "ts", "salt"];
  const missing = needed.filter((k) => p[k] === undefined);
  if (missing.length) {
    throw new PageError(
      `无法解析验证参数（缺 ${missing.join(", ")}）`, "challenge"
    );
  }

  const nonce = solvePow(p.start, p.seed, p.salt, p.difficulty);
  if (nonce === null) {
    throw new PageError("安全验证失败：工作量证明无解", "challenge");
  }

  const response = await fetch(new URL(CHALLENGE_URL, site), {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      ts_orig: String(p.ts_orig),
      ts: String(p.ts),
      nonce: String(nonce),
      seed: p.seed,
    }),
  });
  if (!response.ok) {
    throw new PageError(`验证接口 HTTP ${response.status}`, "challenge");
  }
  let json;
  try {
    json = await response.json();
  } catch {
    throw new PageError("验证接口返回非 JSON", "challenge");
  }
  if (!json.ok) {
    throw new PageError("安全验证被拒绝", "challenge");
  }
}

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

// Fetch one URL, transparently solving the PoW challenge if the server serves
// one. Returns the HTML and the final URL it came from (after redirects).
async function fetchPage(url, site, onBytes, init = {}) {
  const response = await fetch(url, { credentials: "include", ...init });
  let html = await read(response, onBytes);
  const pageUrl = response.url || url;

  if (isChallengePage(html)) {
    await solveChallenge(html, site);
    // Same URL the challenge page itself reloads (location.pathname + search).
    const reloaded = await fetch(pageUrl, { credentials: "include" });
    html = await read(reloaded, onBytes);
    if (isChallengePage(html)) {
      throw new PageError("安全验证未通过", "challenge");
    }
  }
  return { html, pageUrl };
}

export async function getPage(char, onBytes = () => {}, site = SITE) {
  // 1. Submit the search form; fetch follows the 302 to /hanzi-<id>.html
  const { html: searchHtml } = await fetchPage(site, site, onBytes, {
    method: "POST",
    body: new URLSearchParams({ q: char }),
  });

  // 2. Follow the first result link if we got a list, not a character page
  let html = searchHtml;
  const link = html.match(CHARACTER_PAGE)?.[0];
  if (!isCharacterPage(html) && link) {
    ({ html } = await fetchPage(site + link, site, onBytes));
  }

  if (isCharacterPage(html)) return html;
  if (html.includes("安全验证")) {
    throw new PageError(
      "官网要求安全验证：先在这个浏览器里打开 zidian.txcx.com，通过后再重试", "verify");
  }
  throw new PageError("下载到的不是字页（官网可能改版了）", "layout");
}